"""Case lifecycle for an analysis: open the case, store and read its files, then save the result
(or mark it FAILED). Audit entries hold identifiers and counts only."""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Final

from app.core.errors import (
    AppError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    UnreadableDocumentError,
)
from app.domain.entities import Case, CaseDocument, CaseResult, ExtractedField, JsonObject
from app.domain.enums import AuditAction, CaseStage, CaseStatus, DocumentType
from app.domain.ports import (
    AuditEntry,
    CaseRepository,
    DocumentParser,
    ExplainedFinding,
    FileStorage,
    ParsedChunk,
)
from app.services.policy_index import IndexedPolicy, PolicyIndexingService
from app.services.uploads import (
    POLICY_FILE_NAME,
    ClaimUpload,
    UploadedFile,
    UploadLimits,
    check_pdf,
    check_upload_count,
    content_hash,
    document_storage_key,
    safe_file_name,
)

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]
UNEXPECTED_ERROR: Final = "UNEXPECTED"


@dataclass(frozen=True, slots=True)
class AnalysisUploads:
    """The policy (a new upload, or the id of one uploaded before) and the claim papers."""

    policy: UploadedFile | None
    policy_id: str | None
    documents: tuple[ClaimUpload, ...]

    def check(self, limits: UploadLimits) -> None:
        if (self.policy is None) == (self.policy_id is None):
            msg = "Upload the policy or choose a stored policy (one of the two)"
            raise InvalidInputError(msg)
        files = [item.file for item in self.documents]
        if self.policy is not None:
            files.append(self.policy)
        check_upload_count(len(files), limits)
        for item in files:
            check_pdf(item, limits)

    def count(self, document_type: DocumentType) -> int:
        return sum(1 for item in self.documents if item.document_type is document_type)


@dataclass(frozen=True, slots=True)
class ReadDocument:
    document: CaseDocument
    chunks: tuple[ParsedChunk, ...]

    @property
    def document_id(self) -> str:
        return str(self.document.id)


@dataclass(frozen=True, slots=True)
class PreparedCase:
    case: Case
    policy: IndexedPolicy
    documents: tuple[ReadDocument, ...]


@dataclass(frozen=True, slots=True)
class CaseInputs:
    """What is stored on the case besides the files (shown in the case list)."""

    details: JsonObject
    treatment: str | None
    treatment_date: date | None


class CaseWorkflow:
    def __init__(
        self,
        *,
        repository: CaseRepository,
        storage: FileStorage,
        parser: DocumentParser,
        indexing: PolicyIndexingService,
        limits: UploadLimits,
        clock: Clock,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._parser = parser
        self._indexing = indexing
        self._limits = limits
        self._clock = clock

    @property
    def limits(self) -> UploadLimits:
        return self._limits

    def open_case(self, stage: CaseStage, case_id: uuid.UUID | None) -> Case:
        """A new case, or an empty case made earlier with POST /cases for the same stage."""
        if case_id is None:
            case = Case(uuid.uuid4(), stage, CaseStatus.CREATED, self._clock())
            self._repository.add(case)
            self._audit(AuditAction.CASE_CREATED, case.id, {"stage": stage.value})
            return case
        existing = self._repository.get(case_id)
        if existing is None:
            msg = "Case not found"
            raise NotFoundError(msg)
        if existing.stage is not stage or existing.status is not CaseStatus.CREATED:
            msg = "This case is for another stage or has already been analysed"
            raise ConflictError(msg)
        return existing

    def load(self, case: Case, uploads: AnalysisUploads, inputs: CaseInputs) -> PreparedCase:
        policy, policy_name = self._policy(case, uploads)
        documents = tuple(self._read(case.id, upload) for upload in uploads.documents)
        stored = replace(
            case,
            policy_id=policy.policy_id,
            treatment=inputs.treatment,
            treatment_date=inputs.treatment_date,
            details=dict(inputs.details),
            documents=(
                _policy_document(policy, policy_name),
                *(item.document for item in documents),
            ),
        )
        self._repository.update(stored)
        return PreparedCase(stored, policy, documents)

    def complete(
        self,
        prepared: PreparedCase,
        *,
        result: CaseResult,
        report: Mapping[str, object],
        findings: Sequence[ExplainedFinding],
        fields: Sequence[ExtractedField],
        rules_applied: tuple[str, ...],
        versions: Mapping[str, str],
    ) -> Case:
        case = replace(
            prepared.case, status=CaseStatus.ANALYSED, result=result, report=dict(report)
        )
        self._repository.save_analysis(case, findings, fields)
        counts = Counter(item.document.doc_type.value for item in prepared.documents)
        self._audit(
            AuditAction.ANALYSIS_COMPLETED,
            case.id,
            {
                "documents": dict(counts),
                "policy_reused": not prepared.policy.newly_indexed,
                "findings": len(findings),
                **versions,
            },
            rules_applied,
            result.value,
        )
        return case

    def fail(self, case: Case, error: Exception) -> None:
        """Mark the case FAILED and audit the error code; never raises over the original error."""
        code = error.code.value if isinstance(error, AppError) else UNEXPECTED_ERROR
        try:
            current = self._repository.get(case.id) or case
            self._repository.update(replace(current, status=CaseStatus.FAILED))
            self._audit(AuditAction.ANALYSIS_FAILED, case.id, {"error": code})
        except AppError:
            logger.exception("Could not mark the case as failed")

    # ------------------------------------------------------------ helpers

    def _policy(self, case: Case, uploads: AnalysisUploads) -> tuple[IndexedPolicy, str]:
        if uploads.policy is not None:
            name = safe_file_name(uploads.policy.file_name)
            policy = self._indexing.ingest(uploads.policy.data, name)
        elif uploads.policy_id is not None:
            name = POLICY_FILE_NAME
            policy = self._indexing.ingest_stored(uploads.policy_id, name)
        else:  # pragma: no cover - AnalysisUploads.check() rules this out
            msg = "No policy given"
            raise InvalidInputError(msg)
        action = AuditAction.POLICY_INDEXED if policy.newly_indexed else AuditAction.POLICY_REUSED
        self._audit(action, case.id, {"policy_id": policy.policy_id})
        return policy, name

    def _read(self, case_id: uuid.UUID, upload: ClaimUpload) -> ReadDocument:
        document_id = uuid.uuid4()
        key = document_storage_key(case_id, document_id)
        file_name = safe_file_name(upload.file.file_name)
        self._storage.save(key, upload.file.data)
        parsed = self._parser.parse(upload.file.data, file_name)
        if not parsed.chunks:
            msg = f"No text could be read from the {upload.document_type.value} document"
            raise UnreadableDocumentError(msg)
        document = CaseDocument(
            id=document_id,
            doc_type=upload.document_type,
            file_name=file_name,
            storage_key=key,
            content_hash=content_hash(upload.file.data),
            page_count=parsed.page_count,
        )
        return ReadDocument(document, parsed.chunks)

    def _audit(
        self,
        action: AuditAction,
        case_id: uuid.UUID,
        inputs: JsonObject | None = None,
        rules_applied: tuple[str, ...] = (),
        result: str | None = None,
    ) -> None:
        self._repository.record_audit(AuditEntry(action, case_id, inputs, rules_applied, result))


def _policy_document(policy: IndexedPolicy, file_name: str) -> CaseDocument:
    return CaseDocument(
        id=uuid.uuid4(),
        doc_type=DocumentType.POLICY,
        file_name=file_name,
        storage_key=policy.storage_key,
        content_hash=policy.policy_id,
        page_count=policy.page_count,
        policy_id=policy.policy_id,
        is_indexed=True,
    )
