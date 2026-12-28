"""Reads the facts the rules need from one indexed policy.

Values come from the schedule pages and from clauses found by retrieval for each topic (topics,
queries and questions are in config/analysis.yaml). Each fact keeps its policy page as source,
and the clause text behind each source is kept for the explanations.

Known limitations: renewal breaks, porting and non-payable bill lines are not read; the sum
insured is taken as still fully available (earlier claims in the policy year are not known).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Final, TypeVar

from app.domain.analysis_config import TREATMENT_PLACEHOLDER, AnalysisConfig
from app.domain.entities import (
    ExclusionTerm,
    ExtractedField,
    LimitTerms,
    PolicyFacts,
    WaitingPeriodTerm,
)
from app.domain.enums import (
    DocumentType,
    FieldName,
    PolicyQuestion,
    PolicyTermName,
    RetrievalTopic,
    WaitingPeriodKind,
)
from app.domain.evidence import quote_in_text
from app.domain.parsing import TermValue
from app.domain.ports import PolicyChunk
from app.domain.value_objects import DateRange, Duration, Money, Percentage, Sourced, SourceRef
from app.services.clause_check import ClauseChecker, NamedAnswer, chunk_source
from app.services.document_text import Located, TextChunk
from app.services.field_extraction import POLICY_DEFAULT_SOURCE, FieldExtractor, policy_source
from app.services.policy_index import RetrievalService

T = TypeVar("T")
FoundTerms = dict[PolicyTermName, tuple[Sourced[TermValue], Located]]

WAITING_KIND_BY_TERM: Final[Mapping[PolicyTermName, WaitingPeriodKind]] = MappingProxyType(
    {
        PolicyTermName.INITIAL_WAITING_PERIOD: WaitingPeriodKind.INITIAL,
        PolicyTermName.SPECIFIC_ILLNESS_WAITING_PERIOD: WaitingPeriodKind.SPECIFIC_ILLNESS,
        PolicyTermName.PRE_EXISTING_DISEASE_WAITING_PERIOD: WaitingPeriodKind.PRE_EXISTING_DISEASE,
    }
)


EXEMPTION_QUESTION: Final[Mapping[WaitingPeriodKind, PolicyQuestion]] = MappingProxyType(
    {
        WaitingPeriodKind.INITIAL: PolicyQuestion.ACCIDENT_EXEMPT_FROM_INITIAL_WAITING,
        WaitingPeriodKind.SPECIFIC_ILLNESS: (
            PolicyQuestion.ACCIDENT_EXEMPT_FROM_SPECIFIC_ILLNESS_WAITING
        ),
    }
)


@dataclass(frozen=True, slots=True)
class CaseConditions:
    """What the policyholder told us (pre-claim) or what the letter and papers say (post-claim)."""

    treatment: str
    accident: bool = False  # the user says so
    accident_source: SourceRef | None = None  # the claim paper that says so
    pre_existing_condition: bool | None = None
    non_disclosure_concern: bool = False


@dataclass(frozen=True, slots=True)
class Schedule:
    fields: tuple[ExtractedField, ...]
    terms: FoundTerms
    policy_period: Sourced[DateRange] | None


@dataclass(frozen=True, slots=True)
class PolicyReading:
    facts: PolicyFacts
    schedule_fields: tuple[ExtractedField, ...]
    clause_texts: Mapping[SourceRef, str]
    terms_not_found: tuple[PolicyTermName, ...]


@dataclass(slots=True)
class _Session:
    """Per-analysis state: retrieved clauses by topic, and clause text by source."""

    policy_id: str
    treatment: str
    chunks_by_topic: dict[RetrievalTopic, list[PolicyChunk]] = field(default_factory=dict)
    clause_texts: dict[SourceRef, str] = field(default_factory=dict)
    # Clauses that name the treatment because it is covered after a wait or up to a limit.
    covering_texts: set[str] = field(default_factory=set)

    def remember(self, source: SourceRef | None, text: str) -> None:
        if source is not None:
            self.clause_texts.setdefault(source, text)


class PolicyReader:
    def __init__(
        self,
        extractor: FieldExtractor,
        retrieval: RetrievalService,
        checker: ClauseChecker,
        config: AnalysisConfig,
    ) -> None:
        self._extractor = extractor
        self._retrieval = retrieval
        self._checker = checker
        self._config = config

    # ------------------------------------------------------------ schedule

    def read_schedule(self, chunks: Sequence[TextChunk]) -> Schedule:
        """Schedule fields and terms from the first pages (works on parsed or indexed chunks)."""
        first = [c for c in chunks if c.page <= self._config.schedule_max_pages]
        fields = self._extractor.extract_fields(
            DocumentType.POLICY,
            self._config.schedule_fields,
            first,
            policy_source,
            POLICY_DEFAULT_SOURCE,
        )
        terms = self._extractor.extract_terms(self._config.schedule_terms, first, policy_source)
        return Schedule(fields, terms, _policy_period(fields))

    # ------------------------------------------------------------ full reading

    def read(self, policy_id: str, conditions: CaseConditions) -> PolicyReading:
        session = _Session(policy_id, conditions.treatment.strip())
        schedule = self.read_schedule(
            self._retrieval.first_pages(policy_id, self._config.schedule_max_pages)
        )
        terms: FoundTerms = dict(schedule.terms)
        for topic, names in self._config.terms_by_topic.items():
            found = self._extractor.extract_terms(
                names, self._chunks(session, topic), policy_source
            )
            terms.update(self._keep_relevant(found, session.treatment))
        for name, (sourced, located) in terms.items():
            session.remember(sourced.source, located.text)
            if name in self._config.terms_naming_treatment:
                session.covering_texts.add(located.text)

        room_rent = _typed(terms, PolicyTermName.ROOM_RENT_LIMIT_PER_DAY, Money)
        # Before the exclusions: it finds the clause that lists the treatment for a wait.
        waiting_periods = self._waiting_periods(session, terms, conditions)
        facts = PolicyFacts(
            policy_period=schedule.policy_period,
            continuous_cover_since=_cover_since(terms, schedule.fields),
            moratorium_clause=(
                self._clause(session, PolicyQuestion.MORATORIUM_CLAUSE)
                if conditions.non_disclosure_concern
                else None
            ),
            waiting_periods=waiting_periods,
            exclusions=self._exclusions(session),
            limits=LimitTerms(
                sum_insured_remaining=_typed(terms, PolicyTermName.SUM_INSURED, Money),
                sub_limit=_typed(terms, PolicyTermName.SUB_LIMIT, Money),
                room_rent_limit_per_day=room_rent,
                proportionate_deduction_clause=(
                    None
                    if room_rent is None
                    else self._clause(session, PolicyQuestion.PROPORTIONATE_DEDUCTION_CLAUSE)
                ),
                co_payment=_typed(terms, PolicyTermName.CO_PAYMENT_PERCENT, Percentage),
            ),
        )
        requested = {*self._config.schedule_terms}
        for names in self._config.terms_by_topic.values():
            requested.update(names)
        return PolicyReading(
            facts=facts,
            schedule_fields=schedule.fields,
            clause_texts=MappingProxyType(dict(session.clause_texts)),
            terms_not_found=tuple(sorted(requested - set(terms))),
        )

    # ------------------------------------------------------------ helpers

    def _chunks(self, session: _Session, topic: RetrievalTopic) -> list[PolicyChunk]:
        if topic not in session.chunks_by_topic:
            query = self._config.retrieval_queries[topic].replace(
                TREATMENT_PLACEHOLDER, session.treatment
            )
            session.chunks_by_topic[topic] = self._retrieval.search(session.policy_id, query)
        return session.chunks_by_topic[topic]

    def _question(
        self, session: _Session, question: PolicyQuestion
    ) -> tuple[str, list[PolicyChunk]]:
        config = self._config.questions[question]
        statement = config.statement.replace(TREATMENT_PLACEHOLDER, session.treatment)
        chunks = [] if config.topic is None else self._chunks(session, config.topic)
        return statement, chunks

    def _clause(self, session: _Session, question: PolicyQuestion) -> SourceRef | None:
        """The clause that states ``question``'s statement, if the check confirms one."""
        statement, chunks = self._question(session, question)
        answer = self._checker.ask(statement, chunks)
        if answer.chunk is None:
            return None
        session.remember(answer.source, answer.chunk.text)
        return answer.source

    def _named(
        self, session: _Session, question: PolicyQuestion, leave_out: Collection[str] = ()
    ) -> NamedAnswer:
        """Whether ``question`` holds for the treatment; clauses with a text in ``leave_out`` are
        not looked at."""
        if not session.treatment:
            return NamedAnswer(None, None)
        statement, chunks = self._question(session, question)
        chunks = [chunk for chunk in chunks if chunk.text not in leave_out]
        answer = self._checker.ask_named(statement, session.treatment, chunks)
        if answer.chunk is not None:
            session.remember(chunk_source(answer.chunk), answer.chunk.text)
        return answer

    def _keep_relevant(self, found: FoundTerms, treatment: str) -> FoundTerms:
        """Drop terms that must name the treatment (e.g. a sub-limit) when their clause does not."""
        threshold = self._extractor.quote_threshold
        return {
            name: entry
            for name, entry in found.items()
            if name not in self._config.terms_naming_treatment
            or (bool(treatment) and quote_in_text(treatment, entry[1].text, threshold))
        }

    def _waiting_periods(
        self, session: _Session, terms: FoundTerms, conditions: CaseConditions
    ) -> tuple[WaitingPeriodTerm, ...]:
        periods: list[WaitingPeriodTerm] = []
        for name, kind in WAITING_KIND_BY_TERM.items():
            duration = _typed(terms, name, Duration)
            if duration is None:
                continue
            applies, lifted_by = self._applies(session, kind, conditions)
            periods.append(
                WaitingPeriodTerm(kind, duration.value, duration.source, applies, lifted_by)
            )
        return tuple(periods)

    def _applies(
        self, session: _Session, kind: WaitingPeriodKind, conditions: CaseConditions
    ) -> tuple[bool | None, tuple[SourceRef, ...]]:
        """Whether the period applies, and what lifts it. An accident lifts it only if the policy
        says so (confirmed by a quote); it can be cited only if a claim paper shows it."""
        shown = conditions.accident_source
        if kind is WaitingPeriodKind.PRE_EXISTING_DISEASE:
            return conditions.pre_existing_condition, ()
        if kind is WaitingPeriodKind.SPECIFIC_ILLNESS:
            applies = self._listed_for_waiting(session)
            if not applies or shown is None:
                return applies, ()
        elif not conditions.accident and shown is None:
            return True, ()
        exemption = self._clause(session, EXEMPTION_QUESTION[kind])
        if exemption is None:
            # A listed treatment keeps its wait. The initial one is for illnesses, so whether an
            # accident counts stays open.
            return (True if kind is WaitingPeriodKind.SPECIFIC_ILLNESS else None), ()
        return False, (() if shown is None else (exemption, shown))

    def _listed_for_waiting(self, session: _Session) -> bool | None:
        answer = self._named(session, PolicyQuestion.SPECIFIC_ILLNESS_LISTED)
        if answer.applies and answer.chunk is not None:
            naming = self._checker.chunk_naming(session.treatment, [answer.chunk])
            if naming is not None:
                session.covering_texts.add(naming.text)
        return answer.applies

    def _exclusions(self, session: _Session) -> tuple[ExclusionTerm, ...]:
        """Without the clauses that name the treatment because it is covered (after a wait, up to a
        limit): its name there says nothing about an exclusion."""
        answer = self._named(
            session, PolicyQuestion.TREATMENT_EXCLUDED, leave_out=session.covering_texts
        )
        if answer.applies is False or answer.chunk is None:
            return ()
        source = chunk_source(answer.chunk)
        return (ExclusionTerm(source=source, applies=answer.applies, label=session.treatment),)


def _typed(terms: FoundTerms, name: PolicyTermName, kind: type[T]) -> Sourced[T] | None:
    entry = terms.get(name)
    if entry is None:
        return None
    value = entry[0].value
    return Sourced(value, entry[0].source) if isinstance(value, kind) else None


def _field(fields: Sequence[ExtractedField], name: FieldName) -> Sourced[date] | None:
    for item in fields:
        if item.field is name and isinstance(item.value, date):
            return Sourced(item.value, item.source)
    return None


def _policy_period(fields: Sequence[ExtractedField]) -> Sourced[DateRange] | None:
    start = _field(fields, FieldName.POLICY_START_DATE)
    end = _field(fields, FieldName.POLICY_END_DATE)
    if start is None or end is None or end.value < start.value:
        return None
    return Sourced(DateRange(start.value, end.value), start.source)


def _cover_since(terms: FoundTerms, fields: Sequence[ExtractedField]) -> Sourced[date] | None:
    stated = _typed(terms, PolicyTermName.CONTINUOUS_COVER_SINCE, date)
    return stated if stated is not None else _field(fields, FieldName.POLICY_START_DATE)
