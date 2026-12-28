"""Evaluation runner (project document, section 17). Run from backend/:

    python -m tests.evaluation.runner system [--retrieval hybrid|dense] [--cases PRE-01,POST-02]
    python -m tests.evaluation.runner retrieval [--cases ...]
    python -m tests.evaluation.runner baseline
    python -m tests.evaluation.runner export <folder>

- system:    runs the cases through the full system (needs PostgreSQL, Qdrant and a language-model
             key, like the app), scores them against the labels, and compares dense-only with
             hybrid retrieval. ``--retrieval dense`` runs the system itself with dense-only search.
- retrieval: only the dense-only vs hybrid comparison (no language model needed).
- baseline:  scores the chat-app answers entered by hand in baseline_chat_app.yaml.
- export:    writes each case's files and question, to give to a chat app for the baseline.

Reports (Markdown and JSON) are written to --output (default: an evaluation folder next to the
storage folder, which is git-ignored). Evaluation cases are deleted at the end of the run.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from app.container import Container, build_container, close_container, index_version
from app.core.errors import ConfigurationError
from app.core.logging import configure_logging
from app.core.settings import AIProvider, Settings
from app.services.policy_index import RetrievalService
from tests.evaluation.baseline import export_cases, load_baseline
from tests.evaluation.case_set import EvaluationCase, load_case_set
from tests.evaluation.execution import (
    DENSE_ONLY,
    HYBRID,
    AnalysisServices,
    CaseRunner,
    DenseOnlyStore,
    PdfRenderer,
    RetrievalComparison,
)
from tests.evaluation.reporting import EvaluationReport, RunInfo, write_report
from tests.evaluation.scoring import (
    BaselineScore,
    score_baseline,
    score_case,
    summarise,
    summarise_retrieval,
)

REPORT_FOLDER_NAME: Final = "evaluation"
TIMESTAMP_FORMAT: Final = "%Y%m%d-%H%M%S"
CASE_ID_SEPARATOR: Final = ","
CONFIGURATION_ERROR_EXIT: Final = 2


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def _dense_container(container: Container) -> Container:
    settings = container.settings
    store = DenseOnlyStore(
        container.qdrant_client,
        settings.qdrant_collection,
        index_version(settings),
        settings.retrieval_prefetch_limit,
    )
    return dataclasses.replace(container, vector_store=store)


def _model_name(settings: Settings) -> str:
    model = {
        AIProvider.OPENROUTER: settings.openrouter_model,
        AIProvider.HUGGINGFACE: settings.huggingface_model,
        AIProvider.GROQ: settings.groq_model,
    }[settings.ai_provider]
    return f"{settings.ai_provider.value}: {model or 'not set'}"


def _comparison(container: Container) -> RetrievalComparison:
    top_k = container.settings.retrieval_top_k
    dense = _dense_container(container)
    return RetrievalComparison(
        indexing=container.indexing_service(),
        retrievals={
            HYBRID: container.retrieval_service(),
            DENSE_ONLY: RetrievalService(
                container.dense_embedder, container.sparse_embedder, dense.vector_store, top_k
            ),
        },
        config=container.analysis_config,
        repository=container.case_repository,
    )


def _baseline_scores(cases: Sequence[EvaluationCase]) -> tuple[list[BaselineScore], str | None]:
    baseline = load_baseline()
    entries = baseline.entries()
    scores = [score_baseline(case, entries[case.id]) for case in cases if case.id in entries]
    return scores, baseline.tool


def run_system(args: argparse.Namespace, settings: Settings) -> EvaluationReport:
    case_set = load_case_set()
    cases = case_set.select(args.cases)
    report = EvaluationReport(
        RunInfo(
            title="Evaluation: full system",
            started_at=datetime.now(UTC).isoformat(timespec="seconds"),
            case_set_version=case_set.version,
            retrieval_mode=args.retrieval,
            model=_model_name(settings),
        )
    )
    # One fixed model for every case, so results can be compared.
    settings = settings.model_copy(update={"openrouter_fallback_models": []})
    container = build_container(settings)
    try:
        system = _dense_container(container) if args.retrieval == DENSE_ONLY else container
        renderer = PdfRenderer()
        runner = CaseRunner(
            case_set,
            AnalysisServices(
                preclaim=system.preclaim_service(),
                postclaim=system.postclaim_service(),
                cases=system.case_service(),
            ),
            renderer,
        )
        try:
            scores = []
            for case in cases:
                _out(f"Running {case.id} ...")
                scores.append(score_case(case, runner.run(case)))
            report.scores, report.summary = scores, summarise(scores)
            # Before clean-up, while the case policies are still indexed.
            report.retrieval = _comparison(container).run(case_set, cases, renderer)
            report.retrieval_summary = summarise_retrieval(report.retrieval)
        finally:
            runner.cleanup()
    finally:
        close_container(container)
    report.baseline, report.baseline_tool = _baseline_scores(cases)
    return report


def run_retrieval(args: argparse.Namespace, settings: Settings) -> EvaluationReport:
    case_set = load_case_set()
    cases = case_set.select(args.cases)
    container = build_container(settings)
    try:
        results = _comparison(container).run(case_set, cases, PdfRenderer())
    finally:
        close_container(container)
    report = EvaluationReport(
        RunInfo(
            title="Evaluation: retrieval comparison",
            started_at=datetime.now(UTC).isoformat(timespec="seconds"),
            case_set_version=case_set.version,
            notes=(f"top k = {settings.retrieval_top_k}",),
        )
    )
    report.retrieval, report.retrieval_summary = results, summarise_retrieval(results)
    return report


def run_baseline(args: argparse.Namespace, settings: Settings) -> EvaluationReport:
    del settings
    case_set = load_case_set()
    cases = case_set.select(args.cases)
    report = EvaluationReport(
        RunInfo(
            title="Evaluation: chat-app baseline",
            started_at=datetime.now(UTC).isoformat(timespec="seconds"),
            case_set_version=case_set.version,
        )
    )
    report.baseline, report.baseline_tool = _baseline_scores(cases)
    if not report.baseline:
        _out("No chat-app answers entered yet in baseline_chat_app.yaml.")
    return report


def _case_ids(text: str | None) -> list[str] | None:
    if not text:
        return None
    return [part.strip() for part in text.split(CASE_ID_SEPARATOR) if part.strip()]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tests.evaluation.runner")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("system", "run the cases through the full system and score them"),
        ("retrieval", "compare dense-only with hybrid retrieval (no language model)"),
        ("baseline", "score the chat-app answers entered by hand"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--cases", type=_case_ids, default=None, help="e.g. PRE-01,POST-02")
        command.add_argument("--output", type=Path, default=None, help="report folder")
        if name == "system":
            command.add_argument("--retrieval", choices=(HYBRID, DENSE_ONLY), default=HYBRID)
    export = commands.add_parser("export", help="write each case's files for the chat app")
    export.add_argument("folder", type=Path)
    export.add_argument("--cases", type=_case_ids, default=None)
    return parser


RUNNERS: Final = {"system": run_system, "retrieval": run_retrieval, "baseline": run_baseline}


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "export":
        case_set = load_case_set()
        written = export_cases(case_set, case_set.select(args.cases), args.folder)
        _out(f"Wrote {len(written)} case folder(s) to {args.folder}")
        return 0
    settings = Settings()
    configure_logging(settings.log_level)
    try:
        report = RUNNERS[args.command](args, settings)
    except ConfigurationError as exc:
        sys.stderr.write(f"{exc}\n")
        return CONFIGURATION_ERROR_EXIT
    folder = args.output or settings.storage_dir.parent / REPORT_FOLDER_NAME
    stem = f"{args.command}-{datetime.now(UTC).strftime(TIMESTAMP_FORMAT)}"
    markdown, data = write_report(report, folder, stem)
    _out(f"Report: {markdown}\nData:   {data}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
