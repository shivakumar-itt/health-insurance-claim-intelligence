"""Standalone consistency check across claim papers (and the policy schedule, if given).

Nothing is stored or indexed: the files are parsed in memory, fields are extracted and checked,
and the comparison is returned. Each uploaded file gets a temporary id so sources can name it.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from app.core.errors import InvalidInputError, UnreadableDocumentError
from app.domain.entities import CaseDocument, ExtractedField
from app.domain.enums import DocumentType
from app.domain.ports import DocumentParser
from app.domain.rules.cross_document import check_consistency, to_finding
from app.services.analysis_common import AnalysisToolkit, read_claim_fields
from app.services.case_workflow import ReadDocument
from app.services.report import (
    ConsistencyReport,
    ReportModel,
    consistency_out,
    finding_out,
)
from app.services.uploads import (
    ClaimUpload,
    UploadedFile,
    UploadLimits,
    check_pdf,
    check_upload_count,
    content_hash,
    safe_file_name,
)

TRANSIENT_STORAGE_KEY = ""  # nothing is stored for a consistency check
MIN_DOCUMENTS = 1


class CheckedDocumentOut(ReportModel):
    document_id: str
    document_type: DocumentType
    file_name: str


class ConsistencyCheckResult(ReportModel):
    documents: list[CheckedDocumentOut]
    report: ConsistencyReport


class ConsistencyService:
    def __init__(
        self, parser: DocumentParser, toolkit: AnalysisToolkit, limits: UploadLimits
    ) -> None:
        self._parser = parser
        self._toolkit = toolkit
        self._limits = limits

    def check(
        self, policy: UploadedFile | None, documents: Sequence[ClaimUpload]
    ) -> ConsistencyCheckResult:
        if len(documents) < MIN_DOCUMENTS:
            msg = "Upload at least one claim document to check"
            raise InvalidInputError(msg)
        files = [upload.file for upload in documents] + ([policy] if policy else [])
        check_upload_count(len(files), self._limits)
        for item in files:
            check_pdf(item, self._limits)
        kit = self._toolkit
        read = [self._parse(upload) for upload in documents]
        fields: list[ExtractedField] = list(read_claim_fields(kit.extractor, kit.config, read))
        period = None
        if policy is not None:
            parsed = self._parser.parse(policy.data, safe_file_name(policy.file_name))
            schedule = kit.policy_reader.read_schedule(parsed.chunks)
            fields.extend(schedule.fields)
            period = schedule.policy_period
        results = check_consistency(fields, kit.thresholds, period)
        return ConsistencyCheckResult(
            documents=[
                CheckedDocumentOut(
                    document_id=item.document_id,
                    document_type=item.document.doc_type,
                    file_name=item.document.file_name,
                )
                for item in read
            ],
            report=ConsistencyReport(
                results=consistency_out(results),
                findings=[finding_out(to_finding(result)) for result in results],
            ),
        )

    def _parse(self, upload: ClaimUpload) -> ReadDocument:
        file_name = safe_file_name(upload.file.file_name)
        parsed = self._parser.parse(upload.file.data, file_name)
        if not parsed.chunks:
            msg = f"No text could be read from the {upload.document_type.value} document"
            raise UnreadableDocumentError(msg)
        document = CaseDocument(
            id=uuid.uuid4(),
            doc_type=upload.document_type,
            file_name=file_name,
            storage_key=TRANSIENT_STORAGE_KEY,
            content_hash=content_hash(upload.file.data),
            page_count=parsed.page_count,
        )
        return ReadDocument(document, parsed.chunks)
