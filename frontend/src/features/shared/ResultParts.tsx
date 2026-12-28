/** Building blocks shared by the pre-claim and post-claim result screens. */
import type { ReactNode } from 'react';

import { EmptyState } from '../../components/EmptyState';
import { FindingCard } from '../../components/FindingCard';
import { strings } from '../../strings';
import { formatPageCount } from '../../strings/format';
import {
  type AnalysisReport,
  type CaseDetail,
  DocumentType,
  type GuidanceOut,
} from '../../types/api';

export function Tile({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="tile">
      <span className="tile__label">{label}</span>
      <span className="tile__value">{children}</span>
    </div>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

/** Spec 7.2: after indexing, show the policy ID and its page count. */
export function PolicyInfo({ detail }: { detail: CaseDetail }) {
  if (detail.policyId === null) return null;
  const policyDocument = detail.documents.find((doc) => doc.documentType === DocumentType.Policy);
  const pageCount = policyDocument?.pageCount ?? null;
  return (
    <section className="card" aria-label={strings.policy.indexed}>
      <h2>{strings.policy.indexed}</h2>
      <dl className="stack">
        <div>
          <dt className="muted">{strings.policy.policyId}</dt>
          <dd className="mono">{detail.policyId}</dd>
        </div>
        <div>
          <dt className="muted">{strings.policy.pageCount}</dt>
          <dd>
            {pageCount === null ? strings.policy.pageCountReused : formatPageCount(pageCount)}
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function GuidanceList({ title, items }: { title: string; items: GuidanceOut[] }) {
  if (items.length === 0) return null;
  return (
    <Section title={title}>
      <ul className="guidance-list">
        {items.map((item) => (
          <li key={item.code}>{item.text}</li>
        ))}
      </ul>
    </Section>
  );
}

export function FindingsSection({ report }: { report: AnalysisReport }) {
  return (
    <Section title={strings.result.findingsTitle}>
      {report.findings.length === 0 ? (
        <EmptyState>{strings.result.findingsEmpty}</EmptyState>
      ) : (
        <div className="stack">
          {report.findings.map((finding, index) => (
            <FindingCard key={`${finding.findingType}-${String(index)}`} finding={finding} />
          ))}
        </div>
      )}
    </Section>
  );
}

/** Unverified rules, policy terms not found, and the rule/config versions used. */
export function ReportNotes({ report }: { report: AnalysisReport }) {
  return (
    <>
      {report.unverifiedRules.length > 0 && (
        <Section title={strings.result.unverifiedRulesTitle}>
          <p>{strings.result.unverifiedRulesText}</p>
          <ul>
            {report.unverifiedRules.map((rule) => (
              <li key={rule}>{strings.labels.ruleId[rule]}</li>
            ))}
          </ul>
        </Section>
      )}
      {report.policyTermsNotFound.length > 0 && (
        <Section title={strings.result.termsNotFoundTitle}>
          <p>{strings.result.termsNotFoundText}</p>
          <ul>
            {report.policyTermsNotFound.map((term) => (
              <li key={term}>{strings.labels.policyTerm[term]}</li>
            ))}
          </ul>
        </Section>
      )}
      <p className="muted">{strings.result.versions(report.rulesVersion, report.configVersion)}</p>
    </>
  );
}
