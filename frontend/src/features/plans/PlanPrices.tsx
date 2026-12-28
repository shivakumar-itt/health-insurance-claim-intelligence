import { useState } from 'react';

import { strings } from '../../strings';
import { formatCover, formatRupees } from '../../strings/format';
import type { PlanDocument, PlanPriceRow, PlanPriceTable } from '../../types/api';
import { SelectField } from '../shared/SelectField';
import { TextField } from '../shared/TextField';
import { gstText } from './gstText';
import { PlanSourceLink } from './PlanSourceLink';

function ageText({ ageFrom, ageTo }: PlanPriceRow): string {
  if (ageTo === null) return strings.plans.ageAndAbove(ageFrom);
  return ageFrom === ageTo ? String(ageFrom) : strings.plans.ageBand(ageFrom, ageTo);
}

function rowsForAge(rows: readonly PlanPriceRow[], age: string): readonly PlanPriceRow[] {
  if (age.trim() === '') return rows;
  const wanted = Number(age);
  return rows.filter((row) => row.ageFrom <= wanted && (row.ageTo === null || wanted <= row.ageTo));
}

interface PlanPricesProps {
  tables: readonly PlanPriceTable[];
  documents: readonly PlanDocument[];
}

/** The insurer's price tables, one at a time, optionally for one age. */
export function PlanPrices({ tables, documents }: PlanPricesProps) {
  const [chosen, setChosen] = useState('0');
  const [age, setAge] = useState('');
  const table = tables[Number(chosen)];
  if (table === undefined) {
    return (
      <p>
        {strings.plans.noPrice}. {strings.plans.noPriceHint}
      </p>
    );
  }
  const rows = rowsForAge(table.rows, age);
  return (
    <>
      <p className="muted">{strings.plans.pricesNote}</p>
      <div className="field-grid">
        {tables.length > 1 && (
          <SelectField
            label={strings.plans.priceArea}
            options={tables.map((item, index) => ({ value: String(index), label: item.label }))}
            value={chosen}
            onChange={setChosen}
          />
        )}
        <TextField
          label={`${strings.plans.priceAge} ${strings.common.optional}`}
          inputMode="numeric"
          value={age}
          onChange={setAge}
          disabled={false}
        />
      </div>
      <p>
        <strong>{table.label}</strong>. {table.appliesTo}. {gstText(table.gstIncluded)}.
      </p>
      {rows.length === 0 ? (
        <p role="status">{strings.plans.noAge}</p>
      ) : (
        <div className="table-wrap plan-prices" tabIndex={0} aria-label={strings.plans.prices}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">{strings.plans.ageColumn}</th>
                {table.covers.map((cover) => (
                  <th key={cover} scope="col">
                    {formatCover(cover)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.ageFrom}>
                  <th scope="row">{ageText(row)}</th>
                  {table.covers.map((cover, column) => {
                    const amount = row.amounts[column] ?? null;
                    return (
                      <td key={cover}>
                        {amount === null ? strings.plans.notOffered : formatRupees(amount)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <PlanSourceLink documents={documents} documentKey={table.document} page={table.page} />
    </>
  );
}
