import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { strings } from '../strings';
import { ErrorCode } from '../types/api';
import { CASE_ID, caseSummary } from './fixtures';
import { renderAt } from './renderRoute';

describe('Saved cases', () => {
  it('shows a loading state, then the cases with an open link', async () => {
    vi.spyOn(api, 'listCases').mockResolvedValue([caseSummary()]);
    renderAt('/');
    const section = screen.getByRole('region', { name: strings.cases.title });
    expect(within(section).getByRole('status')).toHaveTextContent(strings.common.loading);
    const row = (await screen.findByText('Cataract surgery')).closest('tr') as HTMLElement;
    expect(within(row).getByText(strings.labels.likelihood.LIKELY)).toBeInTheDocument();
    expect(within(row).getByRole('link', { name: strings.cases.open })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}`,
    );
  });

  it('shows the case status when a case has no result', async () => {
    vi.spyOn(api, 'listCases').mockResolvedValue([
      caseSummary({ status: 'FAILED', result: null, treatment: null }),
    ]);
    renderAt('/');
    expect(await screen.findByText(strings.labels.caseStatus.FAILED)).toBeInTheDocument();
    expect(screen.getByText(strings.cases.noTreatment)).toBeInTheDocument();
  });

  it('shows an error with a retry that reloads', async () => {
    const list = vi
      .spyOn(api, 'listCases')
      .mockRejectedValueOnce(new ApiError(503, ErrorCode.ExternalServiceUnavailable, 'down'))
      .mockResolvedValueOnce([]);
    renderAt('/');
    expect(
      await screen.findByText(strings.errors.byCode.EXTERNAL_SERVICE_UNAVAILABLE),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: strings.common.retry }));
    expect(await screen.findByText(strings.cases.empty)).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });

  it('deletes a case after confirmation and reloads the list', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.spyOn(api, 'listCases').mockResolvedValueOnce([caseSummary()]).mockResolvedValueOnce([]);
    const remove = vi.spyOn(api, 'deleteCase').mockResolvedValue(undefined);
    renderAt('/');
    await userEvent.click(await screen.findByRole('button', { name: strings.cases.delete }));
    expect(remove).toHaveBeenCalledWith(CASE_ID);
    expect(await screen.findByText(strings.cases.empty)).toBeInTheDocument();
  });

  it('does not delete when the user cancels', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    vi.spyOn(api, 'listCases').mockResolvedValue([caseSummary()]);
    const remove = vi.spyOn(api, 'deleteCase');
    renderAt('/');
    await userEvent.click(await screen.findByRole('button', { name: strings.cases.delete }));
    expect(remove).not.toHaveBeenCalled();
  });

  it('shows an error when a delete fails', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.spyOn(api, 'listCases').mockResolvedValue([caseSummary()]);
    vi.spyOn(api, 'deleteCase').mockRejectedValue(
      new ApiError(404, ErrorCode.NotFound, 'Case not found.'),
    );
    renderAt('/');
    await userEvent.click(await screen.findByRole('button', { name: strings.cases.delete }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(strings.errors.byCode.NOT_FOUND);
    });
  });
});
