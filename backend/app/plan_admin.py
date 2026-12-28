"""Command line for insurance plans: ``python -m app.plan_admin refresh|review|approve|restore``.

A command, not a web page: the app has no accounts that could protect such a page.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from typing import Final

from app.container import build_container, close_container
from app.core.errors import (
    AICreditsExhaustedError,
    AppError,
    ConfigurationError,
    RateLimitedError,
)
from app.core.logging import configure_logging
from app.core.settings import LogLevel, Settings
from app.domain.plans import PriceTable
from app.services.plan_refresh import PlanDraft, PlanRefreshService

Write = Callable[[str], None]

DONE: Final = 0
FAILED: Final = 1
# These would fail for every plan, so the run stops. Running it again continues where it stopped.
STOP_ERRORS: Final = (ConfigurationError, RateLimitedError, AICreditsExhaustedError)


def refresh(service: PlanRefreshService, plan_ids: Sequence[str], write: Write) -> int:
    failed = False
    for plan_id in plan_ids or service.plan_ids:
        try:
            write(f"{plan_id}: {service.refresh(plan_id).value}")
        except STOP_ERRORS as exc:
            write(f"{plan_id}: FAILED. {exc.message}")
            write("Stopped. Fix this, then run the same command again.")
            return FAILED
        except AppError as exc:
            write(f"{plan_id}: FAILED. {exc.message}")
            failed = True
    return FAILED if failed else DONE


def review(service: PlanRefreshService, plan_ids: Sequence[str], write: Write) -> int:
    for plan_id in plan_ids or service.plan_ids:
        try:
            _write_draft(service.draft(plan_id), write)
        except AppError as exc:
            write(f"{plan_id}: {exc.message}\n")
    return DONE


def _write_draft(found: PlanDraft, write: Write) -> None:
    content = found.draft.content
    write(f"=== {found.plan.id}: {found.plan.insurer}, {found.plan.name}")
    write(f"Product code: {', '.join(content.uins) or 'not found'}")
    for document in content.documents:
        write(f"Document '{document.key}': {document.url}")
    if found.changes:
        write(f"Changed since the approved version: {', '.join(found.changes)}")
    for problem in content.problems:
        write(f"! {problem}")
    for fact in content.facts:
        write(f"- {fact.code} ({fact.document}, page {fact.page}): {fact.value}")
        if fact.quote != fact.value:
            write(f'    The insurer writes: "{fact.quote}"')
    for table in content.price_tables:
        write(f"- PRICES {_table_line(table)}")
    write("")


def _table_line(table: PriceTable) -> str:
    first, last = table.rows[0], table.rows[-1]
    return (
        f"{table.label} ({table.document}, page {table.page}): {len(table.covers)} cover amounts, "
        f"ages {first.age_from} to {last.age_to or f'{last.age_from}+'}"
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.plan_admin", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("refresh", "download documents and read changed ones into drafts"),
        ("review", "show drafts waiting for approval"),
    ):
        commands.add_parser(name, help=text).add_argument("plans", nargs="*")
    approve = commands.add_parser("approve", help="show a draft to visitors")
    approve.add_argument("plan")
    approve.add_argument("--still-sold", action="store_true", help="the insurer still sells it")
    commands.add_parser("restore", help="go back to the earlier version").add_argument("plan")
    return parser


def run(service: PlanRefreshService, arguments: Sequence[str], write: Write) -> int:
    chosen = _parser().parse_args(arguments)
    if chosen.command == "refresh":
        return refresh(service, chosen.plans, write)
    if chosen.command == "review":
        return review(service, chosen.plans, write)
    try:
        if chosen.command == "approve":
            service.approve(chosen.plan, still_sold=chosen.still_sold)
        else:
            service.restore(chosen.plan)
    except AppError as exc:
        write(f"{chosen.plan}: {exc.message}")
        return FAILED
    write(f"{chosen.plan}: now shown to visitors")
    return DONE


def _write_line(line: str) -> None:
    sys.stdout.write(f"{line}\n")


def main() -> int:
    settings = Settings()
    configure_logging(LogLevel.WARNING)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # documents contain the rupee sign
    container = build_container(settings)
    try:
        return run(
            container.plan_refresh_service(),
            sys.argv[1:],
            _write_line,
        )
    finally:
        close_container(container)


if __name__ == "__main__":
    sys.exit(main())
