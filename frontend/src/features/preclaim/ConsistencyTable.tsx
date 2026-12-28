import { EmptyState } from '../../components/EmptyState';
import { StatusPill } from '../../components/StatusPill';
import { consistencyTone } from '../../components/tones';
import { strings } from '../../strings';
import { formatFieldValue, formatSource } from '../../strings/format';
import type { ConsistencyOut, FieldValueOut } from '../../types/api';

function ValueCell({ values }: { values: FieldValueOut[] }) {
  if (values.length === 0) return <td className="muted">{strings.consistency.noValue}</td>;
  return (
    <td>
      {values.map((item, index) => (
        <div key={index}>
          <div>
            {item.value === null ? strings.consistency.noValue : formatFieldValue(item.value)}
          </div>
          <div className="muted">{formatSource(item.source)}</div>
        </div>
      ))}
    </td>
  );
}

/** Field, Document A, Document B and status for each compared field. */
export function ConsistencyTable({ results }: { results: ConsistencyOut[] }) {
  if (results.length === 0) return <EmptyState>{strings.consistency.empty}</EmptyState>;
  const columns = strings.consistency.columns;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">{columns.field}</th>
            <th scope="col">{columns.documentA}</th>
            <th scope="col">{columns.documentB}</th>
            <th scope="col">{columns.status}</th>
          </tr>
        </thead>
        <tbody>
          {results.map((result, index) => (
            <tr key={`${result.field}-${String(index)}`}>
              <th scope="row">{strings.labels.fieldName[result.field]}</th>
              <ValueCell values={result.values.slice(0, 1)} />
              <ValueCell values={result.values.slice(1)} />
              <td>
                <StatusPill
                  tone={consistencyTone[result.status]}
                  label={strings.labels.consistencyStatus[result.status]}
                />
                <div className="muted">{strings.reasons[result.reason]}</div>
                {result.similarity !== null && (
                  <div className="muted">{strings.consistency.similarity(result.similarity)}</div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
