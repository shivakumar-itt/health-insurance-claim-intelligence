import { useState, type SubmitEvent } from 'react';
import { Link } from 'react-router-dom';

import { api } from '../../api/client';
import { routePaths } from '../../app/routes';
import { Button } from '../../components/Button';
import { Disclaimer } from '../../components/Disclaimer';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useSubmit } from '../../hooks/useAsync';
import { strings } from '../../strings';
import type { ClaimPaper } from '../../types/api';
import { ClaimPapersSection } from '../shared/ClaimPapersSection';
import { CLAIM_PAPER_TYPES } from '../shared/documentTypes';
import { Section } from '../shared/ResultParts';
import { ConsistencyTable } from './ConsistencyTable';

/** Consistency check of claim papers against each other (POST /consistency; nothing is saved). */
export function ConsistencyPage() {
  const [papers, setPapers] = useState<ClaimPaper[]>([]);
  const [papersError, setPapersError] = useState<string | undefined>(undefined);
  const { state, submit } = useSubmit(api.checkConsistency);
  const busy = state.status === 'submitting';

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (papers.length === 0) {
      setPapersError(strings.consistency.papersRequired);
      return;
    }
    setPapersError(undefined);
    void submit(papers);
  }

  return (
    <>
      <header className="page-header">
        <h1>{strings.consistency.title}</h1>
        <p>{strings.consistency.intro}</p>
        <Link to={routePaths.preClaim}>{strings.consistency.backToPreClaim}</Link>
      </header>
      <form className="form" noValidate onSubmit={onSubmit}>
        <ClaimPapersSection
          papers={papers}
          onChange={setPapers}
          documentTypes={CLAIM_PAPER_TYPES}
          disabled={busy}
          error={papersError}
        />
        {state.status === 'error' && <ErrorMessage error={state.error} />}
        {busy ? (
          <LoadingState label={strings.common.analysing} />
        ) : (
          <div className="row">
            <Button type="submit">{strings.consistency.submit}</Button>
          </div>
        )}
      </form>
      {state.status === 'success' && (
        <>
          <Section title={strings.consistency.resultTitle}>
            <ConsistencyTable results={state.data.report.results} />
          </Section>
          <Disclaimer />
        </>
      )}
    </>
  );
}
