import { Link } from 'react-router-dom';

import { planPath } from '../../app/routes';
import { strings } from '../../strings';
import { formatCover, formatRupees } from '../../strings/format';
import {
  CheckResult,
  PersonKind,
  type PlanAdvice,
  type PlanSource,
  type SuggestedPlan,
  type SuggestedPrice,
  type SuggestionCheck,
  SuggestionRule,
} from '../../types/api';
import { gstText } from '../plans/gstText';
import { useChat } from './chatContext';
import { PlanSourceItem } from './PlanSourceItem';

const text = strings.chat.suggestions;

const SHOWN_RESULTS = [CheckResult.Fits, CheckResult.Watch, CheckResult.NotChecked] as const;

function needsTexts({ people, cover, budget, illness }: PlanAdvice): string[] {
  const { needs } = text;
  const names = people.map(({ kind, age }) =>
    needs.person(kind === PersonKind.Child ? needs.child : needs.adult, age),
  );
  return [
    ...(names.length > 0 ? [needs.people(names.join(', '))] : []),
    ...(cover === null ? [] : [needs.cover(formatCover(cover))]),
    ...(budget === null ? [] : [needs.budget(formatRupees(budget))]),
    ...(illness === null ? [] : [illness ? needs.illness : needs.noIllness]),
  ];
}

function checkText({ rule, result, label }: SuggestionCheck): string {
  if (rule === SuggestionRule.Budget && result === CheckResult.Watch) {
    return label === null ? text.overBudget : text.budgetOnlyIn(label);
  }
  return label ?? text.rules[rule];
}

/** Adults and children are checked apart; the same line is shown once. */
function withoutRepeats(checks: readonly SuggestionCheck[]): SuggestionCheck[] {
  return [
    ...new Map(checks.map((check) => [`${checkText(check)}|${check.words ?? ''}`, check])).values(),
  ];
}

function SourceLink({ source }: { source: PlanSource }) {
  const page = source.page === null ? '' : strings.common.page(source.page);
  return (
    <PlanSourceItem source={source}>
      {page === '' ? source.document : strings.plans.sourceIn(source.document, page)}
    </PlanSourceItem>
  );
}

function Prices({ prices }: { prices: readonly SuggestedPrice[] }) {
  if (prices.length === 0) return <p className="muted">{text.noPrice}</p>;
  return (
    <ul className="suggestion__prices">
      {prices.map(({ area, amount, gstIncluded, source }, index) => (
        <li key={index}>
          <strong>{formatRupees(amount)}</strong> {strings.plans.aYear}
          <span className="muted">
            {text.priceIn(area, gstText(gstIncluded))} <SourceLink source={source} />
          </span>
        </li>
      ))}
    </ul>
  );
}

function Checks({ checks }: { checks: readonly SuggestionCheck[] }) {
  return (
    <dl className="suggestion__checks">
      {SHOWN_RESULTS.map((result) => {
        const shown = withoutRepeats(checks.filter((check) => check.result === result));
        if (shown.length === 0) return null;
        return (
          <div key={result} className={`suggestion__result suggestion__result--${result}`}>
            <dt>{text.results[result]}</dt>
            {shown.map((check) => (
              <dd key={`${checkText(check)}-${check.words ?? ''}`}>
                {checkText(check)}
                {check.words !== null && (
                  <span className="muted">
                    {text.quote(check.words)}{' '}
                    {check.source !== null && <SourceLink source={check.source} />}
                  </span>
                )}
              </dd>
            ))}
          </div>
        );
      })}
    </dl>
  );
}

function Suggestion({ plan }: { plan: SuggestedPlan }) {
  const { close } = useChat();
  return (
    <li className="suggestion">
      <p className="suggestion__insurer">{plan.insurer}</p>
      {/* On a phone the chat covers the page, so it closes to show the plan. */}
      <Link className="suggestion__name" to={planPath(plan.planId)} onClick={close}>
        {plan.plan}
      </Link>
      {plan.cover !== null && <p>{text.cover(formatCover(plan.cover))}</p>}
      <Prices prices={plan.prices} />
      <Checks checks={plan.checks} />
    </li>
  );
}

/** What the visitor told, the plans that fit, and why. The backend has chosen and ordered them. */
export function PlanSuggestions({ advice }: { advice: PlanAdvice }) {
  const { plans, fitting, ruledOutBy } = advice;
  const reason = ruledOutBy === null ? undefined : text.ruledOutBy[ruledOutBy];
  return (
    <div className="suggestions">
      <ul className="suggestions__needs">
        {needsTexts(advice).map((need) => (
          <li key={need}>{need}</li>
        ))}
      </ul>
      {plans.length === 0 && reason !== undefined && <p>{reason}</p>}
      {plans.length > 0 && (
        <ol className="suggestions__plans">
          {plans.map((plan) => (
            <Suggestion key={plan.planId} plan={plan} />
          ))}
        </ol>
      )}
      {fitting > plans.length && <p>{text.shown(plans.length, fitting)}</p>}
      <p>{text.change}</p>
      {plans.length > 0 && <p className="muted">{text.reminder}</p>}
    </div>
  );
}
