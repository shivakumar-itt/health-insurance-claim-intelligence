"""Ports: the interfaces services depend on. Adapters in ``app/infrastructure`` implement them.

Every port has an adapter (Phase 2: rules; Phase 3: the rest). Services (Phase 4) depend on these
protocols only, never on the adapters.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, TypeVar

from app.domain.entities import (
    Case,
    ChatMessage,
    ExtractedField,
    Finding,
    JsonObject,
    RuleSet,
)
from app.domain.enums import AuditAction, PromptName
from app.domain.plans import PlanVersion, PlanVersionStatus

VectorT_co = TypeVar("VectorT_co", covariant=True)


# ---------------------------------------------------------------- data carried across ports


@dataclass(frozen=True, slots=True)
class ParsedChunk:
    """A structure-aware chunk produced by the parser (page and section kept)."""

    text: str
    page: int
    section: str | None


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    page_count: int
    chunks: tuple[ParsedChunk, ...]


@dataclass(frozen=True, slots=True)
class SparseVector:
    indices: tuple[int, ...]
    values: tuple[float, ...]


DenseVector = tuple[float, ...]


@dataclass(frozen=True, slots=True)
class PolicyChunk:
    """A chunk stored in the vector index; always tied to one policy."""

    policy_id: str
    chunk_id: str
    page: int
    section: str | None
    text: str


@dataclass(frozen=True, slots=True)
class IndexedChunk:
    chunk: PolicyChunk
    dense: DenseVector
    sparse: SparseVector


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    chunk: PolicyChunk
    score: float


@dataclass(frozen=True, slots=True)
class StoredPolicy:
    """A policy that has been uploaded for at least one case (offered for reuse)."""

    policy_id: str
    file_name: str
    page_count: int | None
    last_used_at: datetime


@dataclass(frozen=True, slots=True)
class ExplainedFinding:
    finding: Finding
    explanation: str | None  # None: no explanation passed the evidence checks


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Identifiers, codes and counts only: never document text or personal data."""

    action: AuditAction
    case_id: uuid.UUID | None
    inputs: JsonObject | None = None
    rules_applied: tuple[str, ...] = ()
    result: str | None = None


# ---------------------------------------------------------------- ports


class RuleRepository(Protocol):
    def load(self) -> RuleSet:
        """Load and validate every regulatory rule; raise ConfigurationError if invalid."""
        ...


class DocumentParser(Protocol):
    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        """Parse a PDF (layout, tables, OCR); raise UnreadableDocumentError if it cannot."""
        ...


class PageTextReader(Protocol):
    def pages(self, data: bytes) -> tuple[str, ...]:
        """Text of each page of a PDF, lines as printed; UnreadableDocumentError if none."""
        ...


class PlanDocumentDownloader(Protocol):
    def fetch(self, url: str) -> bytes:
        """The PDF at an allowed public address; raise an AppError saying why if it is refused."""
        ...


class Embedder(Protocol[VectorT_co]):
    def embed_documents(self, texts: Sequence[str]) -> Sequence[VectorT_co]: ...

    def embed_query(self, text: str) -> VectorT_co: ...


DenseEmbedder = Embedder[DenseVector]
SparseEmbedder = Embedder[SparseVector]


class VectorStore(Protocol):
    def has_policy(self, policy_id: str) -> bool:
        """True if the policy is indexed with the current embedding models and chunk size."""
        ...

    def replace_policy(self, policy_id: str, chunks: Sequence[IndexedChunk]) -> None:
        """Index the policy's chunks, replacing any earlier chunks of the same policy."""
        ...

    def search(
        self, policy_id: str, dense: DenseVector, sparse: SparseVector, limit: int
    ) -> list[RetrievedChunk]:
        """Hybrid search merged by Reciprocal Rank Fusion, always filtered by ``policy_id``."""
        ...

    def search_dense(self, policy_id: str, dense: DenseVector, limit: int) -> list[RetrievedChunk]:
        """Dense-only search (evaluation baseline), filtered by ``policy_id``."""
        ...

    def list_chunks(self, policy_id: str, max_page: int) -> list[PolicyChunk]:
        """The policy's chunks on pages 1..``max_page``, in page order (e.g. the schedule)."""
        ...

    def delete_policy(self, policy_id: str) -> None: ...


class AIService(Protocol):
    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        """Fill the named template and return the model's JSON output (validated by the caller)."""
        ...

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str: ...


class FileStorage(Protocol):
    """Stores uploaded files under slash-separated keys, e.g. ``cases/<case-id>/<doc-id>.pdf``."""

    def save(self, key: str, data: bytes) -> None: ...

    def read(self, key: str) -> bytes:
        """Raise NotFoundError if nothing is stored under ``key``."""
        ...

    def delete_prefix(self, prefix: str) -> int:
        """Delete the folder ``prefix`` (whole key segments) and its files; return how many."""
        ...


class CaseRepository(Protocol):
    def add(self, case: Case) -> None:
        """Save a new case with its documents; raise ConflictError if the id exists."""
        ...

    def get(self, case_id: uuid.UUID) -> Case | None: ...

    def list_recent(self, limit: int) -> list[Case]:
        """At most ``limit`` cases, newest first."""
        ...

    def update(self, case: Case) -> None:
        """Replace the stored case and its documents; raise NotFoundError if it does not exist."""
        ...

    def delete(self, case_id: uuid.UUID) -> bool:
        """Delete the case and everything stored for it; False if it did not exist."""
        ...

    def count_cases_with_policy(self, policy_id: str) -> int:
        """How many cases use this policy (decides whether delete-case may drop its index)."""
        ...

    def list_policies(self, limit: int) -> list[StoredPolicy]:
        """Policies uploaded for any case, most recently used first."""
        ...

    def save_analysis(
        self,
        case: Case,
        findings: Sequence[ExplainedFinding],
        fields: Sequence[ExtractedField],
    ) -> None:
        """Store the analysed case and replace its findings and extracted fields, atomically.
        Only fields read from an uploaded document of the case (``source.document_id``) are kept.
        """
        ...

    def record_audit(self, entry: AuditEntry) -> None: ...


class ChatRepository(Protocol):
    """Questions and answers: about a case (deleted with the case), or in a conversation outside any
    case (deleted when its visitor clears it, or when it has not been used for long)."""

    def add(self, message: ChatMessage) -> None:
        """Raise NotFoundError if the case does not exist (any more). A conversation is created by
        its first message."""
        ...

    def list_latest(self, case_id: uuid.UUID, limit: int) -> list[ChatMessage]:
        """The latest ``limit`` messages of the case, oldest first."""
        ...

    def list_conversation(
        self, conversation_id: uuid.UUID, limit: int, used_since: datetime
    ) -> list[ChatMessage]:
        """Its latest ``limit`` messages, oldest first; none if it was last used before
        ``used_since`` or does not exist."""
        ...

    def delete_conversation(self, conversation_id: uuid.UUID) -> None: ...

    def delete_conversations_unused_since(self, when: datetime) -> int:
        """Delete conversations last used before ``when``; return how many."""
        ...


class PlanRepository(Protocol):
    """Versions of the insurance plans. A plan has at most one draft and one approved version."""

    def get(self, plan_id: str, status: PlanVersionStatus) -> PlanVersion | None:
        """The version with this status (the latest approved one for REPLACED)."""
        ...

    def list_approved(self) -> list[PlanVersion]: ...

    def save_draft(self, version: PlanVersion) -> None:
        """Store the draft in place of any earlier draft of the plan."""
        ...

    def mark_checked(self, version_id: uuid.UUID, when: datetime) -> None: ...

    def publish(self, version_id: uuid.UUID, when: datetime) -> None:
        """Make a draft or replaced version the approved one; the approved one becomes REPLACED."""
        ...
