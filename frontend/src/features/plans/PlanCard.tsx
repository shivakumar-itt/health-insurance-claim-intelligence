import { planPath } from '../../app/routes';
import { Badge } from '../../components/Badge';
import { Button, ButtonLink } from '../../components/Button';
import { Icon } from '../../components/Icon';
import { strings } from '../../strings';
import { formatCover, formatDateTime, formatRupees } from '../../strings/format';
import type { PlanExamplePrice, PlanSummary } from '../../types/api';
import { useChat } from '../chat/chatContext';
import { coverText } from './coverText';
import { gstText } from './gstText';

export function PlanPrice({ price }: { price: PlanExamplePrice | null }) {
  if (price === null) {
    return (
      <div className="plan-price plan-price--none">
        <strong>{strings.plans.noPrice}</strong>
        <span className="muted">{strings.plans.noPriceHint}</span>
      </div>
    );
  }
  return (
    <div className="plan-price">
      <p className="plan-price__amount">
        <strong>{formatRupees(price.amount)}</strong> {strings.plans.aYear}
      </p>
      <span className="muted">
        {strings.plans.priceExample(price.age, formatCover(price.cover))}
      </span>
      <span className="muted">{`${price.appliesTo}. ${price.label}. ${gstText(price.gstIncluded)}.`}</span>
    </div>
  );
}

export function PlanCard({ plan }: { plan: PlanSummary }) {
  const { open } = useChat();
  const titleId = `plan-${plan.id}`;
  const facts = [
    { label: strings.plans.coverAmount, value: coverText(plan.covers) },
    ...(plan.waiting === null ? [] : [plan.waiting]),
    ...plan.highlights,
  ];
  return (
    <li className="card plan-card" aria-labelledby={titleId}>
      <header className="plan-card__header">
        <span className="plan-card__mark" aria-hidden="true">
          {plan.insurer.charAt(0)}
        </span>
        <div>
          <p className="plan-card__insurer">{plan.insurer}</p>
          <h3 id={titleId}>{plan.name}</h3>
        </div>
      </header>
      <PlanPrice price={plan.price} />
      <dl className="plan-card__facts">
        {facts.map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd title={fact.value}>{fact.value}</dd>
          </div>
        ))}
      </dl>
      <footer className="plan-card__footer">
        <ButtonLink
          variant="secondary"
          to={planPath(plan.id)}
          aria-label={strings.plans.detailsOf(plan.name)}
        >
          {strings.plans.details}
          <Icon name="arrow" />
        </ButtonLink>
        <Button
          variant="secondary"
          aria-label={strings.plans.askAbout(plan.name)}
          onClick={() => {
            open({ id: plan.id, name: plan.name });
          }}
        >
          <Icon name="chat" />
          {strings.plans.ask}
        </Button>
        {plan.outdated ? (
          <Badge tone="warning">{strings.plans.outdated}</Badge>
        ) : (
          <span className="muted">{strings.plans.checked(formatDateTime(plan.checkedAt))}</span>
        )}
      </footer>
    </li>
  );
}
