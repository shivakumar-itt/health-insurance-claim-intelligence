import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { strings } from '../strings';
import { ErrorCode } from '../types/api';
import { caseDetail, pdfFile, postClaimReport } from './fixtures';
import { renderAt } from './renderRoute';

function group(name: string) {
  return screen.getByRole('group', { name });
}

describe('Post-claim upload', () => {
  it('requires the rejection letter and the policy', async () => {
    const run = vi.spyOn(api, 'runPostClaim');
    renderAt('/postclaim');
    await userEvent.click(screen.getByRole('button', { name: strings.postClaim.submit }));
    expect(screen.getByText(strings.postClaim.letterRequired)).toBeInTheDocument();
    expect(screen.getByText(strings.policy.required)).toBeInTheDocument();
    expect(run).not.toHaveBeenCalled();
  });

  it('sends the letter first as REJECTION_LETTER, then the papers', async () => {
    const detail = caseDetail({ stage: 'POST_CLAIM', report: postClaimReport() });
    const run = vi.spyOn(api, 'runPostClaim').mockResolvedValue(detail);
    vi.spyOn(api, 'getCase').mockResolvedValue(detail);
    renderAt('/postclaim');

    await userEvent.upload(
      within(group(strings.postClaim.letterLegend)).getByLabelText(strings.dropzone.choose),
      pdfFile('letter.pdf'),
    );
    await userEvent.upload(
      within(group(strings.policy.legend)).getByLabelText(strings.dropzone.choose),
      pdfFile('policy.pdf'),
    );
    await userEvent.upload(
      within(group(strings.papers.legend)).getByLabelText(strings.dropzone.chooseMany),
      pdfFile('summary.pdf'),
    );
    await userEvent.click(screen.getByRole('button', { name: strings.postClaim.submit }));

    const upload = run.mock.calls[0]?.[0];
    expect(upload?.policy.kind).toBe('upload');
    expect(upload?.documents.map((doc) => [doc.file.name, doc.documentType])).toEqual([
      ['letter.pdf', 'REJECTION_LETTER'],
      ['summary.pdf', 'HOSPITAL_BILL'],
    ]);
    expect(upload?.details).toEqual({ preExistingCondition: null });
    expect(
      await screen.findByRole('heading', { name: strings.result.postClaimTitle }),
    ).toBeInTheDocument();
  });

  it('does not offer the policy or a second letter as a claim paper type', async () => {
    renderAt('/postclaim');
    await userEvent.upload(
      within(group(strings.papers.legend)).getByLabelText(strings.dropzone.chooseMany),
      pdfFile('bill.pdf'),
    );
    const select = screen.getByLabelText(strings.papers.documentType('bill.pdf'));
    const options = within(select)
      .getAllByRole('option')
      .map((option) => option.textContent);
    expect(options).not.toContain(strings.labels.documentType.POLICY);
    expect(options).not.toContain(strings.labels.documentType.REJECTION_LETTER);
  });

  it('shows a clear message for an unreadable file', async () => {
    vi.spyOn(api, 'runPostClaim').mockRejectedValue(
      new ApiError(422, ErrorCode.UnreadableDocument, 'letter.pdf could not be read'),
    );
    renderAt('/postclaim');
    await userEvent.upload(
      within(group(strings.postClaim.letterLegend)).getByLabelText(strings.dropzone.choose),
      pdfFile('letter.pdf'),
    );
    await userEvent.upload(
      within(group(strings.policy.legend)).getByLabelText(strings.dropzone.choose),
      pdfFile('policy.pdf'),
    );
    await userEvent.click(screen.getByRole('button', { name: strings.postClaim.submit }));
    expect(await screen.findByText(strings.errors.byCode.UNREADABLE_DOCUMENT)).toBeInTheDocument();
    expect(screen.getByText('letter.pdf could not be read')).toBeInTheDocument();
  });
});
