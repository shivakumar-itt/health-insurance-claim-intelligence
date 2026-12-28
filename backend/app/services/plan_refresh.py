"""Keep plans in step with the insurers' documents: download, read into a draft, approve.

Nothing reaches visitors without approval. If a download or the language model fails, nothing is
stored and the approved version stays as it is.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.core.errors import InvalidInputError, NotFoundError, UnreadableDocumentError
from app.core.logging import CONTEXT_KEY
from app.domain.lost_letters import restore_lost_letters
from app.domain.plan_config import PlanDocumentSource, PlanSettings, PlanSource, PriceTableSource
from app.domain.plans import (
    PlanContent,
    PlanDocument,
    PlanFact,
    PlanVersion,
    PlanVersionStatus,
    PriceTable,
)
from app.domain.ports import FileStorage, PageTextReader, PlanDocumentDownloader, PlanRepository
from app.domain.price_table import read_price_columns, read_price_table
from app.services.case_workflow import Clock
from app.services.chat_wording import indian_digits
from app.services.plan_index import PlanDocumentIndex, plan_storage_key
from app.services.plan_reader import PlanDetailReader
from app.services.uploads import content_hash

logger = logging.getLogger(__name__)

# The product code format used by the regulator, e.g. "ABCHLIP26001V012526".
_UIN = re.compile(r"\b[A-Z]{7}\d{5}V\d{6}\b")


class RefreshOutcome(StrEnum):
    UNCHANGED = "UNCHANGED"
    DRAFT_SAVED = "DRAFT_SAVED"


@dataclass(frozen=True, slots=True)
class PlanDraft:
    plan: PlanSource
    draft: PlanVersion
    changes: tuple[str, ...]  # detail codes that differ from the approved version


class PlanRefreshService:
    def __init__(
        self,
        *,
        settings: PlanSettings,
        downloader: PlanDocumentDownloader,
        page_reader: PageTextReader,
        details: Callable[[], PlanDetailReader],  # built only to read, so checking needs no AI key
        plans: PlanRepository,
        storage: FileStorage,
        index: PlanDocumentIndex,
        clock: Clock,
    ) -> None:
        self._settings = settings
        self._downloader = downloader
        self._page_reader = page_reader
        self._details = details
        self._plans = plans
        self._storage = storage
        self._index = index
        self._clock = clock

    @property
    def plan_ids(self) -> tuple[str, ...]:
        return tuple(self._settings.plans)

    # ------------------------------------------------------------ refresh

    def refresh(self, plan_id: str) -> RefreshOutcome:
        plan = self._plan(plan_id)
        files = {d.key: self._downloader.fetch(d.url) for d in plan.documents}
        hashes = {key: content_hash(data) for key, data in files.items()}
        now = self._clock()
        if self._confirm_unchanged(plan, hashes, now):
            return RefreshOutcome.UNCHANGED
        content = self._read_content(plan, files, hashes)
        for key, data in files.items():
            self._storage.save(plan_storage_key(plan_id, hashes[key]), data)
        self._plans.save_draft(
            PlanVersion(
                id=uuid.uuid4(),
                plan_id=plan_id,
                status=PlanVersionStatus.DRAFT,
                settings_version=self._settings.version,
                content=content,
                created_at=now,
                checked_at=now,
            )
        )
        logger.info(
            "Plan draft saved",
            extra={
                CONTEXT_KEY: {
                    "plan": plan_id,
                    "facts": len(content.facts),
                    "price_tables": len(content.price_tables),
                    "problems": len(content.problems),
                }
            },
        )
        return RefreshOutcome.DRAFT_SAVED

    def _confirm_unchanged(
        self, plan: PlanSource, hashes: Mapping[str, str], now: datetime
    ) -> bool:
        """Note the check on every stored version of these same files. True if one of them was also
        read with the current settings, so there is nothing to read again."""
        up_to_date = False
        for status in (PlanVersionStatus.APPROVED, PlanVersionStatus.DRAFT):
            stored = self._plans.get(plan.id, status)
            if stored is not None and _hashes(stored) == hashes:
                self._plans.mark_checked(stored.id, now)
                if status is PlanVersionStatus.APPROVED:
                    self._index.ensure(plan, stored)  # e.g. after the search model was changed
                up_to_date |= stored.settings_version == self._settings.version
        return up_to_date

    # ------------------------------------------------------------ reading

    def _read_content(
        self, plan: PlanSource, files: Mapping[str, bytes], hashes: Mapping[str, str]
    ) -> PlanContent:
        pages = {key: self._readable_pages(data) for key, data in files.items()}
        tables, problems = _price_tables(plan, pages)
        facts = self._read_facts(plan, pages)
        uins = _product_codes(plan, pages)
        if not uins:
            problems.append("No product code (UIN) was found.")
        cover = self._settings.filters.cover_detail
        if tables and all(fact.code != cover for fact in facts):
            facts.append(_covers_with_prices(cover, tables))
        missing = self._labels_not_found(facts)
        if missing:
            problems.append(f"Not found: {', '.join(missing)}.")
        return PlanContent(
            uins=uins,
            documents=tuple(
                PlanDocument(d.key, d.title, d.url, hashes[d.key], len(pages[d.key]))
                for d in plan.documents
            ),
            facts=tuple(facts),
            price_tables=tuple(tables),
            problems=tuple(problems),
        )

    def _readable_pages(self, data: bytes) -> tuple[str, ...]:
        known_words = self._settings.words_with_lost_letters
        return tuple(
            restore_lost_letters(page, known_words) for page in self._page_reader.pages(data)
        )

    def _read_facts(self, plan: PlanSource, pages: Mapping[str, tuple[str, ...]]) -> list[PlanFact]:
        """Each detail from the first document that states it."""
        reader = self._details()
        facts: list[PlanFact] = []
        for document in _documents_with_details(plan):
            for group in self._settings.groups:
                known = {fact.code for fact in facts}
                found = reader.read(plan.name, group, document.key, pages[document.key])
                facts.extend(fact for fact in found if fact.code not in known)
        return facts

    def _labels_not_found(self, facts: Sequence[PlanFact]) -> list[str]:
        found = {fact.code for fact in facts}
        return [
            detail.label
            for group in self._settings.groups
            for detail in group.details
            if detail.code not in found
        ]

    # ------------------------------------------------------------ approval

    def draft(self, plan_id: str) -> PlanDraft:
        plan = self._plan(plan_id)
        draft = self._plans.get(plan_id, PlanVersionStatus.DRAFT)
        if draft is None:
            msg = f"{plan_id} has no draft to review"
            raise NotFoundError(msg)
        approved = self._plans.get(plan_id, PlanVersionStatus.APPROVED)
        return PlanDraft(plan, draft, () if approved is None else _changes(approved, draft))

    def approve(self, plan_id: str, *, still_sold: bool) -> None:
        """Show the draft to visitors. The person approving confirms the insurer still sells it."""
        draft = self.draft(plan_id).draft
        if not still_sold:
            msg = "Confirm that the insurer still sells this plan before approving it"
            raise InvalidInputError(msg)
        self._publish(draft)

    def restore(self, plan_id: str) -> None:
        """Go back to the version that was approved before the current one."""
        self._plan(plan_id)
        earlier = self._plans.get(plan_id, PlanVersionStatus.REPLACED)
        if earlier is None:
            msg = f"{plan_id} has no earlier version"
            raise NotFoundError(msg)
        self._publish(earlier)

    def _publish(self, version: PlanVersion) -> None:
        """Visitors see the version only after the chatbot can search its documents."""
        self._index.ensure(self._plan(version.plan_id), version)
        current = self._plans.get(version.plan_id, PlanVersionStatus.APPROVED)
        self._plans.publish(version.id, self._clock())
        if current is not None:
            self._index.drop_replaced(current, version)

    def _plan(self, plan_id: str) -> PlanSource:
        plan = self._settings.plans.get(plan_id)
        if plan is None:
            msg = f"{plan_id} is not in the plan settings"
            raise NotFoundError(msg)
        return plan


def _documents_with_details(plan: PlanSource) -> list[PlanDocumentSource]:
    return [document for document in plan.documents if document.read_details]


def _product_codes(plan: PlanSource, pages: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
    found = (_UIN.search("\n".join(pages[d.key])) for d in _documents_with_details(plan))
    return tuple(dict.fromkeys(match[0] for match in found if match is not None))


def _price_tables(
    plan: PlanSource, pages: Mapping[str, tuple[str, ...]]
) -> tuple[list[PriceTable], list[str]]:
    """The price tables, and a problem for each one that could not be read safely."""
    tables: list[PriceTable] = []
    problems: list[str] = []
    for source in plan.price_tables:
        try:
            tables.append(_price_table(source, pages[source.document]))
        except UnreadableDocumentError as exc:
            problems.append(f"Prices for {source.label} were left out. {exc.message}.")
    return tables, problems


def _price_table(source: PriceTableSource, pages: tuple[str, ...]) -> PriceTable:
    if source.text_down_columns:
        page, covers, rows = read_price_columns(pages, source.start_after)
    else:
        page, covers, rows = read_price_table(
            pages, source.start_after, source.table_on_page, source.columns
        )
    return PriceTable(
        label=source.label,
        applies_to=source.applies_to,
        gst_included=source.gst_included,
        document=source.document,
        page=page,
        covers=covers,
        rows=rows,
    )


def _covers_with_prices(code: str, tables: Sequence[PriceTable]) -> PlanFact:
    """The cover amounts of the price tables, for a document that lists them nowhere else."""
    amounts = sorted({cover for table in tables for cover in table.covers})
    listed = ", ".join(f"\u20b9{indian_digits(str(amount))}" for amount in amounts)
    return PlanFact(code, listed, listed, tables[0].document, tables[0].page)


def _hashes(version: PlanVersion) -> dict[str, str]:
    return {document.key: document.content_hash for document in version.content.documents}


def _changes(old: PlanVersion, new: PlanVersion) -> tuple[str, ...]:
    def values(version: PlanVersion) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for fact in version.content.facts:
            found.setdefault(fact.code, []).append(fact.value)
        return found

    before, after = values(old), values(new)
    changed = [
        code for code in dict.fromkeys((*before, *after)) if before.get(code) != after.get(code)
    ]
    if old.content.price_tables != new.content.price_tables:
        changed.append("PRICES")
    return tuple(changed)
