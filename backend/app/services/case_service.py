"""Cases: create an empty case, list, read and delete (with its files, and the policy's index when
no other case uses that policy), and list stored policies for reuse."""

from __future__ import annotations

import logging
import uuid

from app.core.errors import NotFoundError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import Case
from app.domain.enums import AuditAction, CaseStage, CaseStatus
from app.domain.ports import AuditEntry, CaseRepository, FileStorage, StoredPolicy
from app.services.case_workflow import Clock
from app.services.policy_index import PolicyIndexingService
from app.services.uploads import case_folder

logger = logging.getLogger(__name__)


class CaseService:
    def __init__(
        self,
        *,
        repository: CaseRepository,
        storage: FileStorage,
        indexing: PolicyIndexingService,
        clock: Clock,
        list_limit: int,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._indexing = indexing
        self._clock = clock
        self._list_limit = list_limit

    def create(self, stage: CaseStage) -> Case:
        case = Case(uuid.uuid4(), stage, CaseStatus.CREATED, self._clock())
        self._repository.add(case)
        self._repository.record_audit(
            AuditEntry(AuditAction.CASE_CREATED, case.id, {"stage": stage.value})
        )
        return case

    def list_recent(self) -> list[Case]:
        return self._repository.list_recent(self._list_limit)

    def get(self, case_id: uuid.UUID) -> Case:
        case = self._repository.get(case_id)
        if case is None:
            msg = "Case not found"
            raise NotFoundError(msg)
        return case

    def delete(self, case_id: uuid.UUID) -> None:
        """Delete the case, its records and files; drop the policy if no other case uses it."""
        case = self.get(case_id)
        self._repository.delete(case_id)
        removed = self._storage.delete_prefix(case_folder(case_id))
        policy_dropped = False
        if case.policy_id is not None and not self._repository.count_cases_with_policy(
            case.policy_id
        ):
            self._indexing.remove(case.policy_id)
            policy_dropped = True
        logger.info(
            "Case deleted",
            extra={CONTEXT_KEY: {"files_removed": removed, "policy_dropped": policy_dropped}},
        )

    def list_policies(self) -> list[StoredPolicy]:
        return self._repository.list_policies(self._list_limit)
