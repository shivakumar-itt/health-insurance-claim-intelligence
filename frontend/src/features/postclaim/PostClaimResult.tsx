import { Disclaimer } from '../../components/Disclaimer';
import { EmptyState } from '../../components/EmptyState';
import { strings } from '../../strings';
import type { AnalysisReport, CaseDetail } from '../../types/api';
import { ResultHero } from '../shared/ResultHero';
import {
  FindingsSection,
  GuidanceList,
  PolicyInfo,
  ReportNotes,
  Section,
  Tile,
} from '../shared/ResultParts';
import { LetterAuditTable } from './LetterAuditTable';

/** The model's plain-words explanations, which passed the evidence checks on the server. */
function explanations(report: AnalysisReport): string[] {
  return report.findings.flatMap((finding) => (finding.explanation ? [finding.explanation] : []));
}

/**
 * Post-claim result: result, insurer's reason, plain-words explanation, letter audit,
 * next steps and the draft grievance letter.
 */
export function PostClaimResult({
  detail,
  report,
}: {
  detail: CaseDetail;
  report: AnalysisReport;
}) {
  const plainWords = explanations(report);
  return (
    <>
      <ResultHero
        title={strings.result.postClaimTitle}
        treatment={detail.treatment}
        resultLabel={strings.result.outcome}
        result={report.result}
      >
        <Tile label={strings.result.findingsCount}>{report.findings.length}</Tile>
      </ResultHero>
      <Disclaimer />
      <GuidanceList title={strings.result.alertsTitle} items={report.alerts} />
      <Section title={strings.result.insurerReasonTitle}>
        {report.insurerReason ? (
          <blockquote className="marked-quote">
            <mark>{report.insurerReason}</mark>
          </blockquote>
        ) : (
          <EmptyState>{strings.result.insurerReasonMissing}</EmptyState>
        )}
      </Section>
      <Section title={strings.result.explanationTitle}>
        {plainWords.length === 0 ? (
          <EmptyState>{strings.result.explanationEmpty}</EmptyState>
        ) : (
          plainWords.map((text, index) => <p key={index}>{text}</p>)
        )}
      </Section>
      <Section title={strings.result.letterAuditTitle}>
        <LetterAuditTable statements={report.letterAudit} />
      </Section>
      <FindingsSection report={report} />
      <GuidanceList title={strings.result.missingEvidenceTitle} items={report.missingEvidence} />
      <GuidanceList title={strings.result.nextStepsTitle} items={report.nextSteps} />
      <Section title={strings.result.grievanceTitle}>
        {report.grievanceDraft ? (
          <>
            <p className="muted">{strings.result.grievanceHint}</p>
            <pre className="letter-draft">{report.grievanceDraft}</pre>
          </>
        ) : (
          <EmptyState>{strings.result.grievanceNone}</EmptyState>
        )}
      </Section>
      <PolicyInfo detail={detail} />
      <ReportNotes report={report} />
    </>
  );
}
