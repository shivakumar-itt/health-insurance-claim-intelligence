import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { strings } from '../strings';
import { ErrorCode } from '../types/api';
import { CASE_ID, caseDetail, pdfFile, POLICY_ID, storedPolicy } from './fixtures';
import { renderAt } from './renderRoute';

function group(name: string) {
  return screen.getByRole('group', { name });
}

describe('Pre-claim upload and details', () => {
  it('asks for the policy and the treatment before sending anything', async () => {
    const run = vi.spyOn(api, 'runPreClaim');
    renderAt('/preclaim');
    await userEvent.click(screen.getByRole('button', { name: strings.preClaim.submit }));
    expect(screen.getByText(strings.policy.required)).toBeInTheDocument();
    expect(screen.getByText(strings.preClaim.treatmentRequired)).toBeInTheDocument();
    expect(run).not.toHaveBeenCalled();
  });

  it('rejects an amount that is not a number', async () => {
    renderAt('/preclaim');
    await userEvent.type(
      screen.getByLabelText(`${strings.preClaim.estimatedCost} ${strings.common.optional}`),
      '12,000 rupees',
    );
    await userEvent.click(screen.getByRole('button', { name: strings.preClaim.submit }));
    expect(screen.getByText(strings.preClaim.amountInvalid)).toBeInTheDocument();
  });

  it('sends a stored policy, the details and typed papers, then opens the result', async () => {
    vi.spyOn(api, 'listPolicies').mockResolvedValue([storedPolicy()]);
    const run = vi.spyOn(api, 'runPreClaim').mockResolvedValue(caseDetail());
    vi.spyOn(api, 'getCase').mockResolvedValue(caseDetail());
    renderAt('/preclaim');

    await userEvent.click(screen.getByLabelText(strings.policy.stored));
    await userEvent.selectOptions(
      await screen.findByLabelText(strings.policy.storedSelect),
      POLICY_ID,
    );
    await userEvent.type(screen.getByLabelText(strings.preClaim.treatment), 'Cataract surgery');
    await userEvent.type(
      screen.getByLabelText(`${strings.preClaim.estimatedCost} ${strings.common.optional}`),
      '45000',
    );
    await userEvent.click(
      within(group(strings.preClaim.preExistingCondition)).getByLabelText('No'),
    );
    await userEvent.click(screen.getByLabelText(strings.preClaim.accident));
    const papers = group(strings.papers.legend);
    await userEvent.upload(within(papers).getByLabelText(strings.dropzone.chooseMany), [
      pdfFile('bill.pdf'),
    ]);
    await userEvent.selectOptions(
      within(papers).getByLabelText(strings.papers.documentType('bill.pdf')),
      'HOSPITAL_BILL',
    );
    await userEvent.click(screen.getByRole('button', { name: strings.preClaim.submit }));

    expect(run).toHaveBeenCalledWith({
      policy: { kind: 'stored', policyId: POLICY_ID },
      documents: [{ file: expect.any(File) as File, documentType: 'HOSPITAL_BILL' }],
      details: {
        treatment: 'Cataract surgery',
        estimatedCost: '45000',
        preExistingCondition: false,
        accident: true,
        nonDisclosureConcern: false,
      },
    });
    expect(
      await screen.findByRole('heading', { name: strings.result.preClaimTitle }),
    ).toBeInTheDocument();
    expect(api.getCase).toHaveBeenCalledWith(CASE_ID);
  });

  it('shows the rate-limit message and keeps the form when the analysis fails', async () => {
    vi.spyOn(api, 'runPreClaim').mockRejectedValue(
      new ApiError(429, ErrorCode.RateLimited, 'slow down'),
    );
    renderAt('/preclaim');
    await userEvent.upload(
      within(group(strings.policy.legend)).getByLabelText(strings.dropzone.choose),
      pdfFile('policy.pdf'),
    );
    await userEvent.type(screen.getByLabelText(strings.preClaim.treatment), 'Knee replacement');
    await userEvent.click(screen.getByRole('button', { name: strings.preClaim.submit }));
    expect(await screen.findByText(strings.errors.byCode.RATE_LIMITED)).toBeInTheDocument();
    expect(screen.getByLabelText(strings.preClaim.treatment)).toHaveValue('Knee replacement');
  });

  it('says so when no stored policies exist', async () => {
    vi.spyOn(api, 'listPolicies').mockResolvedValue([]);
    renderAt('/preclaim');
    await userEvent.click(screen.getByLabelText(strings.policy.stored));
    expect(await screen.findByText(strings.policy.storedEmpty)).toBeInTheDocument();
  });
});

describe('Consistency check', () => {
  it('needs at least one paper', async () => {
    const check = vi.spyOn(api, 'checkConsistency');
    renderAt('/preclaim/consistency');
    await userEvent.click(screen.getByRole('button', { name: strings.consistency.submit }));
    expect(screen.getByText(strings.consistency.papersRequired)).toBeInTheDocument();
    expect(check).not.toHaveBeenCalled();
  });

  it('shows field, document A, document B and status, with the disclaimer', async () => {
    const { consistencyRow } = await import('./fixtures');
    vi.spyOn(api, 'checkConsistency').mockResolvedValue({
      documents: [],
      report: { results: [consistencyRow()], findings: [] },
    });
    renderAt('/preclaim/consistency');
    await userEvent.upload(screen.getByLabelText(strings.dropzone.chooseMany), [
      pdfFile('a.pdf'),
      pdfFile('b.pdf'),
    ]);
    await userEvent.click(screen.getByRole('button', { name: strings.consistency.submit }));

    const row = (await screen.findByText(strings.labels.fieldName.PATIENT_NAME)).closest(
      'tr',
    ) as HTMLElement;
    expect(within(row).getByText('Asha Rao')).toBeInTheDocument();
    expect(within(row).getByText('Hospital bill, page 1')).toBeInTheDocument();
    expect(within(row).getByText('A. Rao')).toBeInTheDocument();
    expect(within(row).getByText('Discharge summary, page 2')).toBeInTheDocument();
    expect(within(row).getByText(strings.labels.consistencyStatus.LIKELY_SAME)).toBeInTheDocument();
    expect(screen.getByText(strings.disclaimer.guidanceOnly)).toBeInTheDocument();
  });
});
