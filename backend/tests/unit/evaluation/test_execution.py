from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import ErrorCode
from app.domain.enums import CaseStage
from tests.evaluation.case_set import CaseSet, EvaluationCase, PaperSpec, PolicySpec, load_case_set
from tests.evaluation.documents import paper_page_texts, policy_page_texts
from tests.evaluation.execution import (
    DENSE_ONLY,
    HYBRID,
    AnalysisServices,
    CaseRunner,
    RetrievalComparison,
    retrieval_query,
)
from tests.unit.services.fakes import FakeParser
from tests.unit.services.harness import Harness, pdf


@dataclass
class FakeRenderer:
    """Small fake PDFs whose pages the fake parser returns as the synthetic texts."""

    parser: FakeParser
    broken_papers: bool = False

    def policy(self, key: str, spec: PolicySpec) -> bytes:
        return self.parser.register(pdf(f"policy {key}"), *policy_page_texts(spec))

    def paper(self, case_id: str, index: int, spec: PaperSpec) -> bytes:
        if self.broken_papers:
            return b"not a pdf"
        return self.parser.register(pdf(f"{case_id} {index}"), *paper_page_texts(spec))


def _set() -> CaseSet:
    return load_case_set()


def _case(case_id: str) -> EvaluationCase:
    return _set().select([case_id])[0]


def _runner(harness: Harness, renderer: FakeRenderer) -> CaseRunner:
    services = AnalysisServices(harness.preclaim(), harness.postclaim(), harness.cases())
    return CaseRunner(_set(), services, renderer)


def test_uploads_carry_the_policy_and_every_paper_with_its_type() -> None:
    harness = Harness()
    case = _case("PRE-10")
    uploads = _runner(harness, FakeRenderer(harness.parser)).uploads(case)
    assert uploads.policy is not None
    assert uploads.policy.file_name == _set().policies[case.policy].file_name
    assert [d.document_type for d in uploads.documents] == [p.type for p in case.papers]


def test_a_pre_claim_case_runs_through_the_service_and_is_cleaned_up() -> None:
    harness = Harness()
    runner = _runner(harness, FakeRenderer(harness.parser))
    outcome = runner.run(_case("PRE-01"))
    assert outcome.error is None
    assert outcome.report is not None
    assert outcome.report.stage is CaseStage.PRE_CLAIM
    assert len(harness.repository.cases) == 1
    runner.cleanup()
    assert harness.repository.cases == {}
    assert harness.store.points == {}


def test_a_post_claim_case_includes_the_letter_audit() -> None:
    harness = Harness()
    harness.ai.letter = {"insurer_reason": "Waiting period not complete.", "statements": []}
    runner = _runner(harness, FakeRenderer(harness.parser))
    outcome = runner.run(_case("POST-01"))
    assert outcome.error is None
    assert outcome.report is not None
    assert outcome.report.stage is CaseStage.POST_CLAIM
    runner.cleanup()
    assert harness.repository.cases == {}


def test_a_failing_case_returns_its_error_code_and_is_still_cleaned_up() -> None:
    harness = Harness()
    runner = _runner(harness, FakeRenderer(harness.parser, broken_papers=True))
    outcome = runner.run(_case("PRE-01"))
    assert outcome.report is None
    assert outcome.error == ErrorCode.UNSUPPORTED_FILE_TYPE.value
    runner.cleanup()
    assert harness.repository.cases == {}


def test_retrieval_query_fills_the_treatment_into_the_topic_template() -> None:
    harness = Harness()
    case = next(c for c in _set().cases if any(r.topic for r in c.labels.retrieval))
    check = next(r for r in case.labels.retrieval if r.topic)
    query = retrieval_query(check, case, harness.config)
    assert "{" not in query
    assert query


def _comparison(harness: Harness) -> RetrievalComparison:
    retrievals = {HYBRID: harness.retrieval(), DENSE_ONLY: harness.retrieval()}
    return RetrievalComparison(harness.indexing(), retrievals, harness.config, harness.repository)


def test_retrieval_comparison_scores_every_check_in_every_mode_and_drops_its_indexes() -> None:
    harness = Harness()
    cases = _set().select(["PRE-02", "PRE-03"])
    results = _comparison(harness).run(_set(), cases, FakeRenderer(harness.parser))
    checks = sum(len(c.labels.retrieval) for c in cases)
    assert len(results) == 2 * checks
    assert {r.mode for r in results} == {HYBRID, DENSE_ONLY}
    assert all(r.retrieved_pages for r in results)
    assert harness.store.points == {}


def test_retrieval_comparison_keeps_an_index_a_saved_case_still_uses() -> None:
    harness = Harness()
    renderer = FakeRenderer(harness.parser)
    case = _case("PRE-03")
    _runner(harness, renderer).run(case)  # saved case on the same policy, not cleaned up
    _comparison(harness).run(_set(), [case], renderer)
    assert len(harness.store.points) == 1
