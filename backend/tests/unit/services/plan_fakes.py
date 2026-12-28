"""An invented insurer, its documents, and in-memory ports for the plan services."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Final

from app.core.errors import ExternalServiceError, NotFoundError
from app.domain.enums import PromptName
from app.domain.plan_config import (
    BudgetPoints,
    FamilyOption,
    IllnessWaitPoints,
    NeedsQuestion,
    PlanCardSettings,
    PlanChatSettings,
    PlanDetail,
    PlanDetailGroup,
    PlanDocumentSource,
    PlanFilterSettings,
    PlanSettings,
    PlanSource,
    Preference,
    PriceTableSource,
    SearchTopic,
    SuggestionSettings,
    UrgentHelp,
    WaitStep,
)
from app.domain.plan_mentions import OtherPlansWords
from app.domain.plan_needs import Need, PersonKind
from app.domain.plans import PlanVersion, PlanVersionStatus
from app.domain.ports import AIService, ParsedDocument
from app.services.chat_answering import ChatAnswerer, ChatLimits
from app.services.plan_advice import PlanAdvisor
from app.services.plan_catalogue import PlanCatalogueService
from app.services.plan_chat import PlanChatService
from app.services.plan_evidence import PlanEvidenceService
from app.services.plan_index import PlanDocumentIndex
from app.services.plan_names import PlanRecogniser
from app.services.plan_reader import PlanDetailReader
from app.services.plan_refresh import PlanRefreshService
from app.services.policy_index import PolicyIndexingService, RetrievalService
from tests.unit.services.fakes import (
    FakeDenseEmbedder,
    FakeParser,
    FakeSparseEmbedder,
    FakeVectorStore,
    MemoryCaseRepository,
    MemoryChatRepository,
    MemoryStorage,
    ScriptedAI,
)

PLAN: Final = "example-care"
OTHER_PLAN: Final = "another-plan"
UIN: Final = "EXAHLIP26001V012526"
SHEET_URL: Final = "https://insurer.example/sheet.pdf"
CHART_URL: Final = "https://insurer.example/chart.pdf"
OTHER_URL: Final = "https://insurer.example/other.pdf"
KEEP_DAYS: Final = 30
START: Final = datetime(2026, 1, 1, tzinfo=UTC)

SHEET: Final = (
    f"Example Care. UIN: {UIN}. Synthetic document.",
    "Sum insured options: 5 / 10 Lakhs. Sold for an individual or as a family floater.",
    "Waiting period of 24 months for pre-existing diseases. Bonus of INR <> per year.",
    "Exclusions: cosmetic surgery. Exclusions: self-inflicted injury. Exclusions: war.",
)
CHART: Final = ("Premium chart\nAge 5L 10L 25L\n0-40 1000 2000 -\n>=41 3000 4000 5000",)


def _detail(code: str, most: int = 1) -> PlanDetail:
    return PlanDetail(code, code.replace("_", " ").capitalize(), f"about {code}", most)


def suggestion_settings() -> SuggestionSettings:
    return SuggestionSettings(
        most_suggested=2,
        start_phrases=("which plan should i",),
        skip_words=("skip",),
        questions=(
            NeedsQuestion("PEOPLE", "Who is it for?", frozenset({Need.PEOPLE})),
            NeedsQuestion("MONEY", "Cover and budget?", frozenset({Need.COVER, Need.BUDGET})),
            NeedsQuestion("HEALTH", "Any illness?", frozenset({Need.ILLNESS, Need.PREFERENCES})),
        ),
        joining_age={PersonKind.ADULT: "ADULT_AGE", PersonKind.CHILD: "CHILD_AGE"},
        family_detail="FAMILY",
        single_type="INDIVIDUAL",
        family_type="FAMILY",
        budget_points=BudgetPoints(within=30, within_in_some_areas=15, not_checked=10, over=0),
        illness_wait=IllnessWaitPoints("EXISTING_WAIT", (WaitStep(24, 20), WaitStep(36, 10)), 5),
        preferences=(
            Preference(
                code="MATERNITY",
                label="Maternity cover",
                detail="MATERNITY",
                for_words=("covered",),
                against_words=("not covered",),
                against_if_number=False,
                points=20,
                not_checked=5,
            ),
            Preference(
                code="NO_CO_PAYMENT",
                label="No share to pay",
                detail="CO_PAYMENT",
                for_words=("no co payment",),
                against_words=(),
                against_if_number=True,
                points=20,
                not_checked=5,
            ),
        ),
        family_prices={},
    )


def plan_settings(version: str = "1") -> PlanSettings:
    sheet = PlanDocumentSource("sheet", "Information sheet", SHEET_URL, read_details=True)
    chart = PlanDocumentSource("chart", "Premium chart", CHART_URL, read_details=False)
    other = PlanDocumentSource("sheet", "Information sheet", OTHER_URL, read_details=True)
    prices = PriceTableSource("chart", "All India", "One person", False, "Premium chart")
    return PlanSettings(
        version=version,
        allowed_hosts=frozenset({"insurer.example"}),
        plans={
            PLAN: PlanSource(PLAN, "Example Insurer", "Example Care", (sheet, chart), (prices,)),
            OTHER_PLAN: PlanSource(OTHER_PLAN, "Another Insurer", "Another Plan", (other,), ()),
        },
        stale_after_days=30,
        blank_values=(re.compile(r"<[^>]*>"),),
        words_with_lost_letters=frozenset({"floater"}),
        card=PlanCardSettings(30, 1_000_000, "EXISTING_WAIT", ("BONUS", "EXCLUSIONS")),
        filters=PlanFilterSettings(
            (500_000, 1_000_000),
            "COVER",
            "FAMILY",
            (
                FamilyOption("INDIVIDUAL", "One person", ("individual",)),
                FamilyOption("FAMILY", "Family", ("floater",)),
            ),
        ),
        groups=(
            PlanDetailGroup("A", "Cover", ("sum insured",), (_detail("COVER"), _detail("FAMILY"))),
            PlanDetailGroup(
                "B",
                "Limits",
                ("waiting", "exclusions"),
                (_detail("EXISTING_WAIT"), _detail("BONUS"), _detail("EXCLUSIONS", most=2)),
            ),
        ),
        chat=PlanChatSettings(
            plans_per_question=2,
            passages_per_question=4,
            price_words=("price", "how much"),
            search_topics=(SearchTopic("family floater", ("floater", "family floater")),),
            urgent_help=(UrgentHelp("Any emergency", "999"),),
            urgent_leave_out=("plan", "cover"),
            compare_words=("compare", "than"),
            name_match_threshold=88,
            exact_below_letters=6,
            everyday_words=frozenset(),
            plan_names={PLAN: ("Example Care",), OTHER_PLAN: ("Another Plan",)},
            insurer_names={
                "Example Insurer": ("Example Insurer",),
                "Another Insurer": ("Another Insurer",),
            },
            claim_page_words=("plans",),
            other_plans=OtherPlansWords(
                ("other", "which"), frozenset({"health"}), ("plan", "insurance"), ("others",)
            ),
            detail_words={
                "EXISTING_WAIT": ("wait", "waiting"),
                "BONUS": ("bonus",),
                "EXCLUSIONS": ("excluded", "exclusions"),
            },
            never_say=("best", "guaranteed"),
            never_say_except=("best to confirm",),
            ask_words=("confirm",),
            never_promise=("will be approved",),
        ),
        suggestions=suggestion_settings(),
    )


def item(detail: str, value: str, quote: str | None = None, page: int = 2) -> dict[str, object]:
    return {"detail": detail, "value": value, "page": page, "quote": quote or value}


GROUP_ITEMS: Final = {
    "COVER": [
        item("COVER", "5 / 10 Lakhs", "Sum insured options: 5 / 10 Lakhs."),
        item("FAMILY", "an individual or as a family floater"),
    ],
    "EXISTING_WAIT": [
        item("EXISTING_WAIT", "24 months", "Waiting period of 24 months for pre-existing", 3),
        item("BONUS", "INR <> per year", "Bonus of INR <> per year.", 3),
        item("EXCLUSIONS", "cosmetic surgery", "Exclusions: cosmetic surgery.", 4),
        item("EXCLUSIONS", "Cosmetic surgery", "Exclusions: cosmetic surgery.", 4),
        item("EXCLUSIONS", "self-inflicted injury", page=4),
        item("EXCLUSIONS", "war", "Exclusions: war", 4),
    ],
}


@dataclass
class PlanAI:
    """Answers each group with prepared items; the code under test decides what is kept."""

    items: Mapping[str, list[dict[str, object]]] = field(default_factory=lambda: GROUP_ITEMS)
    fail_on: str | None = None
    calls: list[Mapping[str, str]] = field(default_factory=list)

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        assert prompt is PromptName.READ_PLAN
        self.calls.append(variables)
        first_code = variables["details"].split(",")[0]
        if first_code == self.fail_on:
            msg = "The AI service failed"
            raise ExternalServiceError(msg)
        return {"items": self.items.get(first_code, [])}

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        raise AssertionError(prompt, variables)


@dataclass
class PlanSite:
    """The insurer's site: address -> page texts. The "PDF" bytes are the pages themselves."""

    files: dict[str, tuple[str, ...]] = field(
        default_factory=lambda: {SHEET_URL: SHEET, CHART_URL: CHART, OTHER_URL: SHEET[:1]}
    )

    def fetch(self, url: str) -> bytes:
        if url not in self.files:
            msg = "insurer.example answered with status 404"
            raise ExternalServiceError(msg)
        return "\f".join(self.files[url]).encode()

    def pages(self, data: bytes) -> tuple[str, ...]:
        return tuple(data.decode().split("\f"))


@dataclass
class PlanStore:
    versions: dict[uuid.UUID, PlanVersion] = field(default_factory=dict)

    def get(self, plan_id: str, status: PlanVersionStatus) -> PlanVersion | None:
        found = [v for v in self.versions.values() if (v.plan_id, v.status) == (plan_id, status)]
        return max(found, key=lambda v: v.approved_at or START, default=None)

    def list_approved(self) -> list[PlanVersion]:
        return [v for v in self.versions.values() if v.status is PlanVersionStatus.APPROVED]

    def save_draft(self, version: PlanVersion) -> None:
        earlier = self.get(version.plan_id, PlanVersionStatus.DRAFT)
        if earlier is not None:
            del self.versions[earlier.id]
        self.versions[version.id] = version

    def mark_checked(self, version_id: uuid.UUID, when: datetime) -> None:
        self.versions[version_id] = replace(self.versions[version_id], checked_at=when)

    def publish(self, version_id: uuid.UUID, when: datetime) -> None:
        if version_id not in self.versions:
            msg = "Plan version not found"
            raise NotFoundError(msg)
        chosen = self.versions[version_id]
        current = self.get(chosen.plan_id, PlanVersionStatus.APPROVED)
        if current is not None:
            self.versions[current.id] = replace(current, status=PlanVersionStatus.REPLACED)
        approved = replace(chosen, status=PlanVersionStatus.APPROVED, approved_at=when)
        self.versions[version_id] = approved


class SiteParser(FakeParser):
    """Parses the "PDFs" of ``PlanSite``."""

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        self.register(data, *data.decode().split("\f"))
        return super().parse(data, file_name)


@dataclass
class PlanHarness:
    settings: PlanSettings = field(default_factory=plan_settings)
    ai: PlanAI = field(default_factory=PlanAI)
    site: PlanSite = field(default_factory=PlanSite)
    store: PlanStore = field(default_factory=PlanStore)
    saved: MemoryStorage = field(default_factory=MemoryStorage)
    parser: SiteParser = field(default_factory=SiteParser)
    vectors: FakeVectorStore = field(default_factory=FakeVectorStore)
    chat_ai: ScriptedAI = field(default_factory=ScriptedAI)
    messages: MemoryChatRepository = field(
        default_factory=lambda: MemoryChatRepository(MemoryCaseRepository())
    )
    now: datetime = START

    def clock(self) -> datetime:
        return self.now

    def later(self, days: int = 1) -> None:
        self.now += timedelta(days=days)

    def reader(self) -> PlanDetailReader:
        return PlanDetailReader(
            self.ai,
            quote_threshold=90,
            max_chars=2_000,
            blank_values=self.settings.blank_values,
        )

    def refresh(self) -> PlanRefreshService:
        return PlanRefreshService(
            settings=self.settings,
            downloader=self.site,
            page_reader=self.site,
            details=self.reader,
            plans=self.store,
            storage=self.saved,
            index=self.index(),
            clock=self.clock,
        )

    def index(self) -> PlanDocumentIndex:
        dense, sparse = FakeDenseEmbedder(), FakeSparseEmbedder()
        indexing = PolicyIndexingService(self.parser, dense, sparse, self.vectors, self.saved)
        retrieval = RetrievalService(dense, sparse, self.vectors, top_k=3)
        return PlanDocumentIndex(indexing, retrieval, self.vectors, self.saved)

    def recogniser(self) -> PlanRecogniser:
        return PlanRecogniser(self.settings)

    def evidence(self) -> PlanEvidenceService:
        return PlanEvidenceService(self.settings, self.catalogue(), self.index(), self.recogniser())

    def answerer(self, ai: Callable[[], AIService]) -> ChatAnswerer:
        return ChatAnswerer(ai, 90, self.recogniser())

    def advisor(self, ai: Callable[[], AIService]) -> PlanAdvisor:
        return PlanAdvisor(self.settings, self.catalogue(), ai)

    def chat(self) -> PlanChatService:
        return PlanChatService(
            messages=self.messages,
            evidence=self.evidence(),
            answerer=self.answerer(lambda: self.chat_ai),
            advisor=self.advisor(lambda: self.chat_ai),
            limits=ChatLimits(question_max_chars=200, context_messages=2, list_limit=3),
            keep_unused=timedelta(days=KEEP_DAYS),
            clock=self.clock,
        )

    def catalogue(self) -> PlanCatalogueService:
        return PlanCatalogueService(self.settings, self.store, self.clock)

    def publish(self, plan_id: str = PLAN) -> None:
        service = self.refresh()
        service.refresh(plan_id)
        service.approve(plan_id, still_sold=True)
