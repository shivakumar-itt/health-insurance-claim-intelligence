import { useCallback, useState } from 'react';

import { api } from '../../api/client';
import { casePath } from '../../app/routes';
import { Button, ButtonLink } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { StatusPill } from '../../components/StatusPill';
import { caseStatusTone, resultTone } from '../../components/tones';
import { useAsync } from '../../hooks/useAsync';
import { strings } from '../../strings';
import { formatDateTime, formatResult } from '../../strings/format';
import type { CaseSummary } from '../../types/api';

function ResultCell({ item }: { item: CaseSummary }) {
  if (item.result !== null) {
    return <StatusPill tone={resultTone[item.result]} label={formatResult(item.result)} />;
  }
  return (
    <StatusPill tone={caseStatusTone[item.status]} label={strings.labels.caseStatus[item.status]} />
  );
}

/** Saved cases on the home screen: list, open and delete. */
export function SavedCasesTable() {
  const cases = useAsync(api.listCases);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<unknown>(null);
  const { reload } = cases;

  const onDelete = useCallback(
    async (caseId: string) => {
      if (!window.confirm(strings.cases.confirmDelete)) return;
      setDeletingId(caseId);
      setDeleteError(null);
      try {
        await api.deleteCase(caseId);
        reload();
      } catch (error) {
        setDeleteError(error);
      } finally {
        setDeletingId(null);
      }
    },
    [reload],
  );

  if (cases.status === 'loading') return <LoadingState />;
  if (cases.status === 'error') return <ErrorMessage error={cases.error} onRetry={reload} />;
  if (cases.data.length === 0) return <EmptyState>{strings.cases.empty}</EmptyState>;

  const columns = strings.cases.columns;
  return (
    <>
      {deleteError !== null && <ErrorMessage error={deleteError} />}
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">{columns.created}</th>
              <th scope="col">{columns.stage}</th>
              <th scope="col">{columns.treatment}</th>
              <th scope="col">{columns.result}</th>
              <th scope="col">{columns.documents}</th>
              <th scope="col">{columns.actions}</th>
            </tr>
          </thead>
          <tbody>
            {cases.data.map((item) => (
              <tr key={item.id}>
                <td>{formatDateTime(item.createdAt)}</td>
                <td>{strings.labels.stage[item.stage]}</td>
                <td>{item.treatment ?? strings.cases.noTreatment}</td>
                <td>
                  <ResultCell item={item} />
                </td>
                <td>{item.documentCount}</td>
                <td>
                  <div className="row">
                    <ButtonLink variant="secondary" to={casePath(item.id)}>
                      {strings.cases.open}
                    </ButtonLink>
                    <Button
                      variant="danger"
                      disabled={deletingId !== null}
                      onClick={() => void onDelete(item.id)}
                    >
                      {deletingId === item.id ? strings.cases.deleting : strings.cases.delete}
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
