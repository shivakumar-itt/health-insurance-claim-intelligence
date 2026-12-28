import { strings } from '../strings';
import { detailLabel, formatDetailValue, formatMoney, formatSource } from '../strings/format';
import type { FindingOut } from '../types/api';
import { Badge } from './Badge';
import { StatusPill } from './StatusPill';
import { outcomeTone } from './tones';
import './components.css';

function shownDetails(finding: FindingOut): [string, string][] {
  return Object.entries(finding.details).flatMap(([key, value]) => {
    const label = detailLabel(key);
    return label === null ? [] : [[label, formatDetailValue(key, value)] as [string, string]];
  });
}

/** One finding: what was checked, the outcome, why, and the pages it rests on. */
export function FindingCard({ finding }: { finding: FindingOut }) {
  const details = shownDetails(finding);
  const hasMore = details.length > 0 || finding.rulesApplied.length > 0;
  return (
    <article className="finding-card">
      <header className="finding-card__header">
        <Badge>{strings.labels.findingType[finding.findingType]}</Badge>
        <StatusPill
          tone={outcomeTone[finding.outcome]}
          label={strings.labels.checkOutcome[finding.outcome]}
        />
        {finding.requiresConfirmation && <Badge tone="info">{strings.finding.pleaseConfirm}</Badge>}
      </header>
      <p className="finding-card__reason">{strings.reasons[finding.reason]}</p>
      {finding.explanation && <p className="finding-card__explanation">{finding.explanation}</p>}
      {finding.deduction !== null && (
        <p className="finding-card__line">
          <strong>{strings.finding.deduction}:</strong> {formatMoney(finding.deduction)}
        </p>
      )}
      <div className="finding-card__sources">
        <strong>{strings.finding.sources}</strong>
        {finding.sources.length === 0 ? (
          strings.finding.noSources
        ) : (
          <ul className="source-list">
            {finding.sources.map((source, index) => (
              <li key={index}>{formatSource(source)}</li>
            ))}
          </ul>
        )}
      </div>
      {hasMore && (
        <details className="finding-card__more">
          <summary>{strings.finding.more}</summary>
          {details.length > 0 && (
            <dl className="finding-card__details" aria-label={strings.finding.details}>
              {details.map(([label, value]) => (
                <div key={label} className="finding-card__detail">
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          )}
          {finding.rulesApplied.length > 0 && (
            <div className="finding-card__line">
              <strong>{strings.finding.rules}:</strong>{' '}
              <ul className="inline-list">
                {finding.rulesApplied.map((rule) => (
                  <li key={rule.ruleId}>
                    {strings.labels.ruleId[rule.ruleId]} ({strings.labels.ruleStatus[rule.status]})
                  </li>
                ))}
              </ul>
            </div>
          )}
        </details>
      )}
    </article>
  );
}
