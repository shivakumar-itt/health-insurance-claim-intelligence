import { EmptyState } from '../../components/EmptyState';
import { StatusPill } from '../../components/StatusPill';
import { letterAuditTone } from '../../components/tones';
import { strings } from '../../strings';
import { formatSource } from '../../strings/format';
import type { LetterStatementOut } from '../../types/api';

/** Each statement in the rejection letter, checked against the papers and the policy. */
export function LetterAuditTable({ statements }: { statements: LetterStatementOut[] }) {
  if (statements.length === 0) return <EmptyState>{strings.result.letterAuditEmpty}</EmptyState>;
  const columns = strings.result.letterAuditColumns;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">{columns.statement}</th>
            <th scope="col">{columns.basis}</th>
            <th scope="col">{columns.clause}</th>
            <th scope="col">{columns.status}</th>
            <th scope="col">{columns.evidence}</th>
          </tr>
        </thead>
        <tbody>
          {statements.map((statement, index) => (
            <tr key={index}>
              <td>{statement.text}</td>
              <td>{strings.labels.rejectionBasis[statement.basis]}</td>
              <td>{statement.citedClause ?? strings.common.notAvailable}</td>
              <td>
                <StatusPill
                  tone={letterAuditTone[statement.status]}
                  label={strings.labels.letterAuditStatus[statement.status]}
                />
              </td>
              <td>
                <div>{formatSource(statement.source)}</div>
                {statement.clauseSource && (
                  <div className="muted">{formatSource(statement.clauseSource)}</div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
