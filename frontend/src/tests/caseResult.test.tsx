import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { strings } from '../strings';
import { ErrorCode } from '../types/api';
import { CASE_ID, caseDetail, POLICY_ID, postClaimReport, preClaimReport } from './fixtures';
import { renderAt } from './renderRoute';

const path = `/cases/${CASE_ID}`;

describe('Pre-claim result', () => {
  it('shows the tiles, findings with pages, checklist, consistency and the disclaimer', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(caseDetail());
    renderAt(path);

    expect(
      await screen.findByRole('heading', { name: strings.result.preClaimTitle }),
    ).toBeInTheDocument();
    expect(screen.getByText(strings.disclaimer.guidanceOnly)).toBeInTheDocument();
    expect(screen.getByText(strings.labels.likelihood.UNCERTAIN)).toBeInTheDocument();
    expect(screen.getByText(/87,500/)).toBeInTheDocument();
    expect(screen.getByText(/12,500/)).toBeInTheDocument();
    expect(screen.getByText('Policy, page 12, section “Waiting periods”')).toBeInTheDocument();

    const checklist = screen.getByRole('region', { name: strings.result.checklistTitle });
    expect(within(checklist).getByText(strings.result.checklistMissing)).toBeInTheDocument();
    expect(within(checklist).getByText(strings.result.checklistNotUploaded)).toBeInTheDocument();

    const consistency = screen.getByRole('region', { name: strings.result.consistencyTitle });
    expect(within(consistency).getByText('Asha Rao')).toBeInTheDocument();

    expect(screen.getByText('Waiting period not complete')).toBeInTheDocument();
    expect(screen.getByText(strings.labels.policyTerm.SUB_LIMIT)).toBeInTheDocument();
    expect(screen.getAllByText(strings.labels.ruleId.WAITING_PERIOD_INITIAL_MAX).length).toBe(1);
  });

  it('shows the policy ID and page count after indexing', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(caseDetail());
    renderAt(path);
    const policy = await screen.findByRole('region', { name: strings.policy.indexed });
    expect(within(policy).getByText(POLICY_ID)).toBeInTheDocument();
    expect(within(policy).getByText(strings.common.pages(32))).toBeInTheDocument();
  });

  it('says when a payable estimate is not available', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({ report: preClaimReport({ payableEstimate: null, findings: [] }) }),
    );
    renderAt(path);
    expect(await screen.findAllByText(strings.common.notAvailable)).toHaveLength(2);
    expect(screen.getByText(strings.result.findingsEmpty)).toBeInTheDocument();
  });
});

describe('Post-claim result', () => {
  it('shows the result, reason, explanation, letter audit, next steps and draft letter', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({
        stage: 'POST_CLAIM',
        result: 'GROUNDS_TO_CHALLENGE',
        report: postClaimReport(),
      }),
    );
    renderAt(path);

    expect(
      await screen.findByRole('heading', { name: strings.result.postClaimTitle }),
    ).toBeInTheDocument();
    expect(screen.getByText(strings.disclaimer.guidanceOnly)).toBeInTheDocument();
    expect(
      screen.getByText(strings.labels.postClaimResult.GROUNDS_TO_CHALLENGE),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Claim rejected under the initial waiting period clause.'),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText('Your policy says the waiting period is 24 months.').length,
    ).toBeGreaterThan(0);

    const audit = screen.getByRole('region', { name: strings.result.letterAuditTitle });
    const row = within(audit)
      .getByText('The treatment falls in the waiting period.')
      .closest('tr') as HTMLElement;
    expect(
      within(row).getByText(strings.labels.letterAuditStatus.CONTRADICTED),
    ).toBeInTheDocument();
    expect(within(row).getByText('Rejection letter, page 1')).toBeInTheDocument();
    expect(within(row).getByText('Policy, page 7')).toBeInTheDocument();

    expect(screen.getByText('Ask the insurer for pre-authorisation')).toBeInTheDocument();
    expect(screen.getByText(/I ask you to review my claim/)).toBeInTheDocument();
  });

  it('explains why there is no draft letter', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({
        stage: 'POST_CLAIM',
        report: postClaimReport({
          result: 'APPEARS_JUSTIFIED',
          grievanceDraft: null,
          insurerReason: null,
          letterAudit: [],
        }),
      }),
    );
    renderAt(path);
    expect(await screen.findByText(strings.result.grievanceNone)).toBeInTheDocument();
    expect(screen.getByText(strings.result.insurerReasonMissing)).toBeInTheDocument();
    expect(screen.getByText(strings.result.letterAuditEmpty)).toBeInTheDocument();
  });
});

describe('Opening a saved case', () => {
  it('shows a loading state, then a not-found error with retry', async () => {
    vi.spyOn(api, 'getCase').mockRejectedValue(
      new ApiError(404, ErrorCode.NotFound, 'Case not found.'),
    );
    renderAt(path);
    expect(screen.getByRole('status')).toHaveTextContent(strings.common.loading);
    expect(await screen.findByText(strings.errors.byCode.NOT_FOUND)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: strings.common.retry })).toBeInTheDocument();
  });

  it('explains when a case has no report', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({ status: 'FAILED', result: null, report: null }),
    );
    renderAt(path);
    expect(await screen.findByText(strings.cases.notAnalysed)).toBeInTheDocument();
    expect(screen.getByText(strings.disclaimer.guidanceOnly)).toBeInTheDocument();
  });
});
