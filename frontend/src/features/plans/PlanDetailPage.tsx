import { useCallback } from 'react';
import { Link, useParams } from 'react-router-dom';

import { api } from '../../api/client';
import { routePaths } from '../../app/routes';
import { Badge } from '../../components/Badge';
import { Disclaimer } from '../../components/Disclaimer';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useAsync } from '../../hooks/useAsync';
import { strings } from '../../strings';
import { formatDateTime } from '../../strings/format';
import type { PlanDetailGroup, PlanDocument, PlanFact, PlanPage } from '../../types/api';
import { useChatAboutPlan } from '../chat/chatContext';
import { coverText } from './coverText';
import { PlanPrice } from './PlanCard';
import { PlanPrices } from './PlanPrices';
import { PlanSourceLink } from './PlanSourceLink';
import './plans.css';

interface GroupProps {
  group: PlanDetailGroup;
  documents: readonly PlanDocument[];
}

/** The insurer's sentence is shown unless the value already is that sentence. */
function addsWords({ value, quote }: PlanFact): boolean {
  const words = (text: string) =>
    text
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, ' ')
      .trim();
  return words(quote) !== words(value);
}

function DetailGroup({ group, documents }: GroupProps) {
  return (
    <section className="card">
      <h2>{group.title}</h2>
      <dl className="plan-details">
        {group.details.map((detail) => (
          <div key={detail.label}>
            <dt>{detail.label}</dt>
            <dd>
              {detail.facts.length === 0 ? (
                <span className="muted">{strings.plans.notStated}</span>
              ) : (
                <ul>
                  {detail.facts.map((fact) => (
                    <li key={fact.value}>
                      {fact.value}
                      <PlanSourceLink
                        documents={documents}
                        documentKey={fact.document}
                        page={fact.page}
                      />
                      {addsWords(fact) && (
                        <blockquote className="plan-quote">
                          {strings.plans.quote(fact.quote)}
                        </blockquote>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function LoadedPlan({ page }: { page: PlanPage }) {
  const { plan, documents } = page;
  useChatAboutPlan(plan.id, plan.name);
  return (
    <>
      <header className="plan-hero">
        <div>
          <p className="plan-hero__insurer">{plan.insurer}</p>
          <h1>{plan.name}</h1>
          <p>
            {strings.plans.coverAmount}: {coverText(plan.covers)}
          </p>
          <p className="plan-hero__meta">
            {page.uins.length > 0 && `${strings.plans.code}: ${page.uins.join(', ')}. `}
            {strings.plans.checked(formatDateTime(plan.checkedAt))}.
          </p>
          {plan.outdated && <Badge tone="warning">{strings.plans.outdated}</Badge>}
        </div>
        <PlanPrice price={plan.price} />
      </header>
      <Disclaimer />
      {page.groups.map((group) => (
        <DetailGroup key={group.title} group={group} documents={documents} />
      ))}
      <section className="card">
        <h2>{strings.plans.prices}</h2>
        <PlanPrices tables={page.priceTables} documents={documents} />
      </section>
      <section className="card">
        <h2>{strings.plans.documents}</h2>
        <ul>
          {documents.map((document) => (
            <li key={document.key}>
              <a href={document.url} target="_blank" rel="noopener noreferrer">
                {document.title}
                <span className="visually-hidden"> {strings.plans.opensNewTab}</span>
              </a>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function PlanLoader({ planId }: { planId: string }) {
  const load = useCallback(() => api.getPlan(planId), [planId]);
  const page = useAsync(load);
  if (page.status === 'loading') return <LoadingState />;
  if (page.status === 'error') return <ErrorMessage error={page.error} onRetry={page.reload} />;
  return <LoadedPlan page={page.data} />;
}

/** One insurance plan: every detail with a link to its page in the insurer's document. */
export function PlanDetailPage() {
  const { planId = '' } = useParams();
  return (
    <>
      <Link to={routePaths.home}>{strings.plans.back}</Link>
      <PlanLoader key={planId} planId={planId} />
    </>
  );
}
