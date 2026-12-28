import { Disclaimer } from '../../components/Disclaimer';
import { EmptyState } from '../../components/EmptyState';
import { StatusPill } from '../../components/StatusPill';
import { strings } from '../../strings';
import { formatMoney } from '../../strings/format';
import type { AnalysisReport, CaseDetail, ChecklistItemOut } from '../../types/api';
import { ResultHero } from '../shared/ResultHero';
import {
  FindingsSection,
  GuidanceList,
  PolicyInfo,
  ReportNotes,
  Section,
  Tile,
} from '../shared/ResultParts';
import { ConsistencyTable } from './ConsistencyTable';

function checklistStatus(item: ChecklistItemOut): string {
  if (item.provided === null) return strings.result.checklistNotUploaded;
  return item.provided ? strings.result.checklistProvided : strings.result.checklistMissing;
}

function Checklist({ items }: { items: ChecklistItemOut[] }) {
  if (items.length === 0) return <EmptyState>{strings.result.checklistEmpty}</EmptyState>;
  return (
    <ul className="stack plain-list">
      {items.map((item) => (
        <li key={item.code} className="checklist-item">
          <StatusPill
            tone={item.provided === false ? 'warning' : item.provided ? 'success' : 'neutral'}
            label={checklistStatus(item)}
          />
          <span>{item.text}</span>
        </li>
      ))}
    </ul>
  );
}

function KeyFigures({ report }: { report: AnalysisReport }) {
  const payable = report.payableEstimate;
  return (
    <>
      <Tile label={strings.result.estimatedPayable}>
        {payable === null ? strings.common.notAvailable : formatMoney(payable.payable)}
      </Tile>
      <Tile label={strings.result.likelyDeductions}>
        {payable === null ? strings.common.notAvailable : formatMoney(payable.deductionsTotal)}
      </Tile>
      <Tile label={strings.result.findingsCount}>{report.findings.length}</Tile>
    </>
  );
}

/** Pre-claim result: summary tiles, findings with pages, documents checklist, consistency. */
export function PreClaimResult({ detail, report }: { detail: CaseDetail; report: AnalysisReport }) {
  return (
    <>
      <ResultHero
        title={strings.result.preClaimTitle}
        treatment={detail.treatment}
        resultLabel={strings.result.likelihood}
        result={report.result}
      >
        <KeyFigures report={report} />
      </ResultHero>
      <Disclaimer />
      <GuidanceList title={strings.result.alertsTitle} items={report.alerts} />
      <FindingsSection report={report} />
      <Section title={strings.result.checklistTitle}>
        <Checklist items={report.checklist} />
      </Section>
      <Section title={strings.result.consistencyTitle}>
        <ConsistencyTable results={report.consistency} />
      </Section>
      <GuidanceList title={strings.result.missingEvidenceTitle} items={report.missingEvidence} />
      <GuidanceList title={strings.result.nextStepsTitle} items={report.nextSteps} />
      <PolicyInfo detail={detail} />
      <ReportNotes report={report} />
    </>
  );
}
