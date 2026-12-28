"""Loads ``config/analysis.yaml`` into the domain ``AnalysisConfig`` (validated, fail fast).

The file holds business content (fields to read, retrieval queries, checklists, guidance texts).
Shape is validated strictly here: unknown keys, unknown enum names, missing topics or questions,
and unknown text placeholders all raise ConfigurationError naming the problem.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Annotated, Final, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.errors import ConfigurationError
from app.core.logging import CONTEXT_KEY
from app.domain.analysis_config import (
    STATEMENT_PLACEHOLDER,
    TREATMENT_PLACEHOLDER,
    AnalysisConfig,
    GuidanceCondition,
    GuidanceItem,
    GuidanceRule,
    PolicyQuestionConfig,
    RequiredDocument,
)
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    DocumentType,
    FieldName,
    Likelihood,
    PolicyQuestion,
    PolicyTermName,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
    RetrievalTopic,
)

logger = logging.getLogger(__name__)

ALLOWED_PLACEHOLDERS: Final = frozenset({TREATMENT_PLACEHOLDER, STATEMENT_PLACEHOLDER})
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
CODE_PATTERN: Final = r"^[A-Z][A-Z0-9_]*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _When(_Strict):
    results: list[Likelihood | PostClaimResult] = Field(default_factory=list)
    reasons: list[ReasonCode] = Field(default_factory=list)
    outcomes: list[CheckOutcome] = Field(default_factory=list)
    has_deduction: bool | None = None
    missing_documents: bool | None = None
    unverified_bases: list[RejectionBasis] = Field(default_factory=list)


class _Guidance(_Strict):
    code: str = Field(pattern=CODE_PATTERN)
    text: str = Field(min_length=1)
    stages: list[CaseStage] = Field(min_length=1)
    when: _When = Field(default_factory=_When)


class _Document(_Strict):
    code: str = Field(pattern=CODE_PATTERN)
    text: str = Field(min_length=1)
    document_type: DocumentType | None


class _Question(_Strict):
    topic: RetrievalTopic | None
    statement: str = Field(min_length=1)


class _Extraction(_Strict):
    schedule_max_pages: int = Field(ge=1)
    schedule_fields: list[FieldName] = Field(min_length=1)
    schedule_terms: list[PolicyTermName]
    fields_by_document_type: dict[DocumentType, list[FieldName]]
    terms_by_topic: dict[RetrievalTopic, list[PolicyTermName]]
    terms_naming_treatment: list[PolicyTermName] = Field(default_factory=list)
    accident_papers: list[DocumentType] = Field(min_length=1)

    @model_validator(mode="after")
    def _every_claim_document_type(self) -> Self:
        expected = set(DocumentType) - {DocumentType.POLICY}
        missing = sorted(expected - set(self.fields_by_document_type))
        if missing:
            msg = f"extraction.fields_by_document_type is missing {', '.join(missing)}"
            raise ValueError(msg)
        if DocumentType.POLICY in self.fields_by_document_type:
            msg = "the policy is read through schedule_fields, not fields_by_document_type"
            raise ValueError(msg)
        return self


class _Explanations(_Strict):
    never_say: list[Annotated[str, Field(min_length=1)]]


class _Retrieval(_Strict):
    queries: dict[RetrievalTopic, str]

    @model_validator(mode="after")
    def _every_topic(self) -> Self:
        missing = sorted(set(RetrievalTopic) - set(self.queries))
        if missing:
            msg = f"retrieval.queries is missing {', '.join(missing)}"
            raise ValueError(msg)
        return self


class _AnalysisFile(_Strict):
    version: str = Field(min_length=1)
    extraction: _Extraction
    retrieval: _Retrieval
    questions: dict[PolicyQuestion, _Question]
    explanations: _Explanations
    documents: dict[CaseStage, list[_Document]]
    alerts: list[_Guidance]
    missing_evidence: list[_Guidance]
    next_steps: list[_Guidance]

    @model_validator(mode="after")
    def _complete(self) -> Self:
        missing_questions = sorted(set(PolicyQuestion) - set(self.questions))
        if missing_questions:
            msg = f"questions is missing {', '.join(missing_questions)}"
            raise ValueError(msg)
        missing_stages = sorted(set(CaseStage) - set(self.documents))
        if missing_stages:
            msg = f"documents is missing {', '.join(missing_stages)}"
            raise ValueError(msg)
        return self


class YamlAnalysisConfigLoader:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> AnalysisConfig:
        document = _read(self._path)
        _check_placeholders(document)
        config = _to_config(document)
        logger.info("Analysis config loaded", extra={CONTEXT_KEY: {"version": config.version}})
        return config


def _read(path: Path) -> _AnalysisFile:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return _AnalysisFile.model_validate(raw)
    except OSError as exc:
        msg = f"{path.name}: cannot be read ({exc.strerror})"
        raise ConfigurationError(msg) from exc
    except yaml.YAMLError as exc:
        msg = f"{path.name}: is not valid YAML"
        raise ConfigurationError(msg) from exc
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        msg = f"{path.name}: invalid analysis config ({problems})"
        raise ConfigurationError(msg) from exc


def _check_placeholders(document: _AnalysisFile) -> None:
    texts = [*document.retrieval.queries.values()]
    texts.extend(question.statement for question in document.questions.values())
    for text in texts:
        unknown = set(_PLACEHOLDER.findall(text)) - ALLOWED_PLACEHOLDERS
        if unknown:
            msg = f"analysis config uses unknown placeholder(s): {', '.join(sorted(unknown))}"
            raise ConfigurationError(msg)


def _guidance(entries: list[_Guidance]) -> tuple[GuidanceRule, ...]:
    return tuple(
        GuidanceRule(
            item=GuidanceItem(entry.code, entry.text),
            stages=frozenset(entry.stages),
            when=GuidanceCondition(
                results=frozenset(entry.when.results),
                reasons=frozenset(entry.when.reasons),
                outcomes=frozenset(entry.when.outcomes),
                has_deduction=entry.when.has_deduction,
                missing_documents=entry.when.missing_documents,
                unverified_bases=frozenset(entry.when.unverified_bases),
            ),
        )
        for entry in entries
    )


def _to_config(document: _AnalysisFile) -> AnalysisConfig:
    extraction = document.extraction
    return AnalysisConfig(
        version=document.version,
        fields_by_document_type={
            doc_type: tuple(fields)
            for doc_type, fields in extraction.fields_by_document_type.items()
        },
        schedule_fields=tuple(extraction.schedule_fields),
        schedule_terms=tuple(extraction.schedule_terms),
        schedule_max_pages=extraction.schedule_max_pages,
        retrieval_queries=dict(document.retrieval.queries),
        terms_by_topic={topic: tuple(terms) for topic, terms in extraction.terms_by_topic.items()},
        terms_naming_treatment=frozenset(extraction.terms_naming_treatment),
        accident_papers=tuple(extraction.accident_papers),
        questions={
            name: PolicyQuestionConfig(question.topic, question.statement)
            for name, question in document.questions.items()
        },
        required_documents={
            stage: tuple(
                RequiredDocument(GuidanceItem(item.code, item.text), item.document_type)
                for item in items
            )
            for stage, items in document.documents.items()
        },
        alerts=_guidance(document.alerts),
        missing_evidence=_guidance(document.missing_evidence),
        next_steps=_guidance(document.next_steps),
        explanations_never_say=tuple(document.explanations.never_say),
    )
