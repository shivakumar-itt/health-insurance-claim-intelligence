import { useCallback } from 'react';
import { Link, useParams } from 'react-router-dom';

import { api } from '../../api/client';
import { routePaths } from '../../app/routes';
import { Disclaimer } from '../../components/Disclaimer';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useAsync } from '../../hooks/useAsync';
import { strings } from '../../strings';
import { type AnalysisReport, type CaseDetail, CaseStage } from '../../types/api';
import { useChatAboutClaim } from '../chat/chatContext';
import { PostClaimResult } from '../postclaim/PostClaimResult';
import { PreClaimResult } from '../preclaim/PreClaimResult';

function Report({ detail, report }: { detail: CaseDetail; report: AnalysisReport }) {
  useChatAboutClaim(detail.id, detail.stage);
  return detail.stage === CaseStage.PreClaim ? (
    <PreClaimResult detail={detail} report={report} />
  ) : (
    <PostClaimResult detail={detail} report={report} />
  );
}

function CaseResult({ detail }: { detail: CaseDetail }) {
  const { report } = detail;
  if (report === null) {
    return (
      <>
        <header className="page-header">
          <h1>{strings.cases.caseTitle(strings.labels.stage[detail.stage])}</h1>
          <p>{strings.labels.caseStatus[detail.status]}</p>
        </header>
        <Disclaimer />
        <p>{strings.cases.notAnalysed}</p>
      </>
    );
  }
  return <Report detail={detail} report={report} />;
}

function LoadedCase({ caseId }: { caseId: string }) {
  const load = useCallback(() => api.getCase(caseId), [caseId]);
  const detail = useAsync(load);
  if (detail.status === 'loading') return <LoadingState />;
  if (detail.status === 'error')
    return <ErrorMessage error={detail.error} onRetry={detail.reload} />;
  return <CaseResult detail={detail.data} />;
}

/** Opens a saved case and shows the result screen for its stage. */
export function CasePage() {
  const { caseId = '' } = useParams();
  return (
    <>
      <LoadedCase key={caseId} caseId={caseId} />
      <Link to={routePaths.home}>{strings.cases.backHome}</Link>
    </>
  );
}
