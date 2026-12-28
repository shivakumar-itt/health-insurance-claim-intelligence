"""In-memory fakes of the ports, and a scripted language model, for service tests.

The scripted model behaves like a careful one: it copies a configured value only if the value's
quote is in the text it was given, and reports the page the quote is on. Everything is synthetic.
"""

from __future__ import annotations

import math
import re
import uuid
import zlib
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Final

from app.core.errors import ConflictError, NotFoundError
from app.domain.entities import Case, ChatMessage, ExtractedField
from app.domain.enums import PromptName
from app.domain.ports import (
    AuditEntry,
    DenseVector,
    ExplainedFinding,
    IndexedChunk,
    ParsedChunk,
    ParsedDocument,
    PolicyChunk,
    RetrievedChunk,
    SparseVector,
    StoredPolicy,
)

_PAGE_MARK = re.compile(r"\[Page (\d+)[^\]]*\]")
_WORD = re.compile(r"[a-z]+")
VOCABULARY_SIZE: Final = 256


def page_of(quote: str, marked_text: str) -> int | None:
    """The page (from ``[Page n]`` markers) whose text contains ``quote``."""
    parts = _PAGE_MARK.split(marked_text)
    for index in range(1, len(parts) - 1, 2):
        if quote.lower() in parts[index + 1].lower():
            return int(parts[index])
    return None


# ---------------------------------------------------------------- language model


CHAT_PROMPTS: Final = (PromptName.ANSWER_QUESTION, PromptName.ANSWER_PLAN_QUESTION)


@dataclass
class ScriptedAI:
    """``values``: field/term name -> candidate texts (the quote is the value itself).
    ``answers``: statement fragment -> supporting quote (None = "not supported")."""

    values: Mapping[str, Sequence[str]] = field(default_factory=dict)
    answers: Mapping[str, str | None] = field(default_factory=dict)
    letter: Mapping[str, object] | None = None
    explain: Callable[[Mapping[str, str]], Mapping[str, object]] | None = None
    chat: Callable[[Mapping[str, str]], Mapping[str, object]] | None = None
    needs: Callable[[Mapping[str, str]], Mapping[str, object]] | None = None
    grievance: str = "[Policyholder name] asks the insurer to review the decision."
    calls: list[tuple[PromptName, dict[str, str]]] = field(default_factory=list)

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        self.calls.append((prompt, dict(variables)))
        if prompt is PromptName.EXTRACT_FIELDS:
            return self._extract(variables)
        if prompt is PromptName.VERIFY_FINDING:
            return self._verify(variables)
        if prompt is PromptName.AUDIT_LETTER:
            return dict(self.letter or {"insurer_reason": None, "statements": []})
        if prompt is PromptName.EXPLAIN_CLAUSE:
            return self._explain(variables)
        if prompt in CHAT_PROMPTS and self.chat is not None:
            return self.chat(variables)
        if prompt is PromptName.READ_PLAN_NEEDS and self.needs is not None:
            return self.needs(variables)
        msg = f"unexpected prompt {prompt}"
        raise AssertionError(msg)

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        self.calls.append((prompt, dict(variables)))
        return self.grievance

    def prompts(self) -> list[PromptName]:
        return [prompt for prompt, _ in self.calls]

    def _extract(self, variables: Mapping[str, str]) -> Mapping[str, object]:
        text = variables["document_text"]
        items: list[dict[str, object]] = []
        for name in variables["fields"].split("\n"):
            found = next(
                (v for v in self.values.get(name, ()) if page_of(v, text) is not None), None
            )
            items.append(
                {
                    "field": name,
                    "value": found,
                    "page": None if found is None else page_of(found, text),
                    "quote": found,
                }
            )
        return {"fields": items}

    def _verify(self, variables: Mapping[str, str]) -> Mapping[str, object]:
        statement, evidence = variables["statement"], variables["evidence_text"]
        for fragment, quote in self.answers.items():
            if fragment.lower() in statement.lower():
                supported = quote is not None and quote.lower() in evidence.lower()
                return {"supported": supported, "evidence_quote": quote, "reason": "scripted"}
        return {"supported": False, "evidence_quote": None, "reason": "scripted"}

    def _explain(self, variables: Mapping[str, str]) -> Mapping[str, object]:
        if self.explain is not None:
            return self.explain(variables)
        first_sentence = variables["clause_text"].split(".")[0]
        return {"explanation": "This clause applies to your case.", "clause_quote": first_sentence}


# ---------------------------------------------------------------- parsing and retrieval


@dataclass
class FakeParser:
    """Returns the pages registered for given file bytes (one chunk per paragraph)."""

    documents: dict[bytes, tuple[str, ...]] = field(default_factory=dict)
    parsed: int = 0

    def register(self, data: bytes, *pages: str) -> bytes:
        self.documents[data] = pages
        return data

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        del file_name
        self.parsed += 1
        pages = self.documents[data]
        chunks = tuple(
            ParsedChunk(text=paragraph.strip(), page=number, section=f"Page {number}")
            for number, page in enumerate(pages, start=1)
            for paragraph in page.split("\n\n")
            if paragraph.strip()
        )
        return ParsedDocument(page_count=len(pages), chunks=chunks)


def _bag_of_words(text: str) -> tuple[float, ...]:
    counts = Counter(
        zlib.crc32(word.encode()) % VOCABULARY_SIZE for word in _WORD.findall(text.lower())
    )
    vector = [float(counts.get(i, 0)) for i in range(VOCABULARY_SIZE)]
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return tuple(v / norm for v in vector)


class FakeDenseEmbedder:
    def embed_documents(self, texts: Sequence[str]) -> list[DenseVector]:
        return [_bag_of_words(text) for text in texts]

    def embed_query(self, text: str) -> DenseVector:
        return _bag_of_words(text)


class FakeSparseEmbedder:
    def embed_documents(self, texts: Sequence[str]) -> list[SparseVector]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> SparseVector:
        del text
        return SparseVector((), ())


@dataclass
class FakeVectorStore:
    """Policies by id; search ranks one policy's chunks by cosine similarity (dense only)."""

    points: dict[str, list[IndexedChunk]] = field(default_factory=dict)
    searches: list[str] = field(default_factory=list)

    def has_policy(self, policy_id: str) -> bool:
        return policy_id in self.points

    def replace_policy(self, policy_id: str, chunks: Sequence[IndexedChunk]) -> None:
        self.points[policy_id] = list(chunks)

    def search(
        self, policy_id: str, dense: DenseVector, sparse: SparseVector, limit: int
    ) -> list[RetrievedChunk]:
        del sparse
        return self.search_dense(policy_id, dense, limit)

    def search_dense(self, policy_id: str, dense: DenseVector, limit: int) -> list[RetrievedChunk]:
        self.searches.append(policy_id)
        scored = [
            RetrievedChunk(item.chunk, sum(a * b for a, b in zip(dense, item.dense, strict=True)))
            for item in self.points.get(policy_id, [])
        ]
        scored.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_id))
        return scored[:limit]

    def list_chunks(self, policy_id: str, max_page: int) -> list[PolicyChunk]:
        chunks = [i.chunk for i in self.points.get(policy_id, []) if i.chunk.page <= max_page]
        return sorted(chunks, key=lambda chunk: (chunk.page, chunk.chunk_id))

    def delete_policy(self, policy_id: str) -> None:
        self.points.pop(policy_id, None)


# ---------------------------------------------------------------- storage and cases


@dataclass
class MemoryStorage:
    files: dict[str, bytes] = field(default_factory=dict)

    def save(self, key: str, data: bytes) -> None:
        self.files[key] = data

    def read(self, key: str) -> bytes:
        if key not in self.files:
            msg = "No stored file"
            raise NotFoundError(msg)
        return self.files[key]

    def delete_prefix(self, prefix: str) -> int:
        keys = [key for key in self.files if key.startswith(prefix + "/")]
        for key in keys:
            del self.files[key]
        return len(keys)


@dataclass
class MemoryCaseRepository:
    cases: dict[uuid.UUID, Case] = field(default_factory=dict)
    audit: list[AuditEntry] = field(default_factory=list)
    findings: dict[uuid.UUID, list[ExplainedFinding]] = field(default_factory=dict)
    fields: dict[uuid.UUID, list[ExtractedField]] = field(default_factory=dict)

    def add(self, case: Case) -> None:
        if case.id in self.cases:
            msg = "exists"
            raise ConflictError(msg)
        self.cases[case.id] = case

    def get(self, case_id: uuid.UUID) -> Case | None:
        return self.cases.get(case_id)

    def list_recent(self, limit: int) -> list[Case]:
        ordered = sorted(self.cases.values(), key=lambda c: c.created_at, reverse=True)
        return ordered[:limit]

    def update(self, case: Case) -> None:
        if case.id not in self.cases:
            msg = "Case not found"
            raise NotFoundError(msg)
        self.cases[case.id] = case

    def delete(self, case_id: uuid.UUID) -> bool:
        self.audit = [entry for entry in self.audit if entry.case_id != case_id]
        return self.cases.pop(case_id, None) is not None

    def count_cases_with_policy(self, policy_id: str) -> int:
        return sum(1 for case in self.cases.values() if case.policy_id == policy_id)

    def list_policies(self, limit: int) -> list[StoredPolicy]:
        del limit
        return []

    def save_analysis(
        self,
        case: Case,
        findings: Sequence[ExplainedFinding],
        fields: Sequence[ExtractedField],
    ) -> None:
        self.update(case)
        self.findings[case.id] = list(findings)
        self.fields[case.id] = list(fields)

    def record_audit(self, entry: AuditEntry) -> None:
        self.audit.append(entry)

    def actions(self, case_id: uuid.UUID) -> list[str]:
        return [entry.action.value for entry in self.audit if entry.case_id == case_id]


@dataclass
class MemoryChatRepository:
    """Like the database: messages need an existing case and go when it goes."""

    cases: MemoryCaseRepository
    messages: list[ChatMessage] = field(default_factory=list)

    def add(self, message: ChatMessage) -> None:
        if message.case_id is not None and self.cases.get(message.case_id) is None:
            msg = "Case not found"
            raise NotFoundError(msg)
        self.messages.append(message)

    def list_latest(self, case_id: uuid.UUID, limit: int) -> list[ChatMessage]:
        return [m for m in self.messages if m.case_id == case_id][-limit:]

    def list_conversation(
        self, conversation_id: uuid.UUID, limit: int, used_since: datetime
    ) -> list[ChatMessage]:
        found = [m for m in self.messages if m.conversation_id == conversation_id]
        return found[-limit:] if found and found[-1].created_at >= used_since else []

    def delete_conversation(self, conversation_id: uuid.UUID) -> None:
        self.messages = [m for m in self.messages if m.conversation_id != conversation_id]

    def delete_conversations_unused_since(self, when: datetime) -> int:
        last_used = {m.conversation_id: m.created_at for m in self.messages if m.conversation_id}
        unused = [i for i, used in last_used.items() if used < when]
        for conversation_id in unused:
            self.delete_conversation(conversation_id)
        return len(unused)


def stored_case(repository: MemoryCaseRepository, case_id: uuid.UUID) -> Case:
    case = repository.get(case_id)
    assert case is not None
    return replace(case)
