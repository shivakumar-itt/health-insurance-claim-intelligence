import { useState } from 'react';

import { api } from '../../api/client';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useAsync } from '../../hooks/useAsync';
import { strings } from '../../strings';
import { formatCover } from '../../strings/format';
import type { PlanList } from '../../types/api';
import { SelectField } from '../shared/SelectField';
import { TextField } from '../shared/TextField';
import { PlanCard } from './PlanCard';
import { filterPlans, NO_FILTERS, type PlanFilters } from './planFilters';
import './plans.css';

function PlanBrowser({ found }: { found: PlanList }) {
  const [filters, setFilters] = useState<PlanFilters>(NO_FILTERS);
  const set = (change: Partial<PlanFilters>) => {
    setFilters((current) => ({ ...current, ...change }));
  };
  const insurers = [...new Set(found.plans.map((plan) => plan.insurer))];
  const shown = filterPlans(found.plans, filters);
  return (
    <>
      <form
        className="plan-filters"
        role="search"
        aria-label={strings.plans.filters}
        onSubmit={(event) => {
          event.preventDefault();
        }}
      >
        <TextField
          label={strings.plans.search}
          value={filters.search}
          onChange={(search) => {
            set({ search });
          }}
          disabled={false}
        />
        <SelectField
          label={strings.plans.insurer}
          any={strings.plans.anyInsurer}
          options={insurers.map((insurer) => ({ value: insurer, label: insurer }))}
          value={filters.insurer}
          onChange={(insurer) => {
            set({ insurer });
          }}
        />
        <SelectField
          label={strings.plans.cover}
          any={strings.plans.anyCover}
          options={found.coverOptions.map((cover) => ({
            value: String(cover),
            label: formatCover(cover),
          }))}
          value={filters.cover}
          onChange={(cover) => {
            set({ cover });
          }}
        />
        <SelectField
          label={strings.plans.family}
          any={strings.plans.anyFamily}
          options={found.familyOptions.map(({ code, label }) => ({ value: code, label }))}
          value={filters.family}
          onChange={(family) => {
            set({ family });
          }}
        />
        <label className="plan-filters__priced">
          <input
            type="checkbox"
            checked={filters.pricedOnly}
            onChange={(event) => {
              set({ pricedOnly: event.target.checked });
            }}
          />
          {strings.plans.pricedOnly}
        </label>
      </form>
      <p className="muted" role="status">
        {strings.plans.shown(shown.length, found.plans.length)}
      </p>
      {shown.length === 0 ? (
        <div className="stack plan-no-match">
          <EmptyState>{strings.plans.noMatch}</EmptyState>
          <Button
            variant="secondary"
            onClick={() => {
              setFilters(NO_FILTERS);
            }}
          >
            {strings.plans.clear}
          </Button>
        </div>
      ) : (
        <ul className="plan-grid">
          {shown.map((plan) => (
            <PlanCard key={plan.id} plan={plan} />
          ))}
        </ul>
      )}
    </>
  );
}

/** Health insurance plans on the home page: search, filters and one card per approved plan. */
export function PlansSection() {
  const plans = useAsync(api.listPlans);
  return (
    <section className="plans" aria-labelledby="home-plans">
      <header className="page-header">
        <h2 id="home-plans">{strings.plans.title}</h2>
        <p>{strings.plans.intro}</p>
      </header>
      {plans.status === 'loading' && <LoadingState />}
      {plans.status === 'error' && <ErrorMessage error={plans.error} onRetry={plans.reload} />}
      {plans.status === 'success' &&
        (plans.data.plans.length === 0 ? (
          <EmptyState>{strings.plans.empty}</EmptyState>
        ) : (
          <PlanBrowser found={plans.data} />
        ))}
    </section>
  );
}
