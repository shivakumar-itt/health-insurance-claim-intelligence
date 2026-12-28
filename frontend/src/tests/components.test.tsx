import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/client';
import { ErrorMessage } from '../components/ErrorMessage';
import { FileDropzone } from '../components/FileDropzone';
import { FindingCard } from '../components/FindingCard';
import { strings } from '../strings';
import { formatDateTime } from '../strings/format';
import { ErrorCode } from '../types/api';
import { finding, pdfFile } from './fixtures';

describe('ErrorMessage', () => {
  it.each([
    [ErrorCode.RateLimited, 429],
    [ErrorCode.ExternalServiceUnavailable, 503],
    [ErrorCode.UnreadableDocument, 422],
    [ErrorCode.NetworkError, 0],
  ])('shows the plain message for %s', (code, status) => {
    render(<ErrorMessage error={new ApiError(status, code, 'server text', 'req-1')} />);
    expect(screen.getByRole('alert')).toHaveTextContent(strings.errors.byCode[code]);
    expect(screen.getByText(strings.errors.requestId('req-1'))).toBeInTheDocument();
  });

  it('shows the server message for input problems but not for server faults', () => {
    const { rerender } = render(
      <ErrorMessage error={new ApiError(413, ErrorCode.FileTooLarge, 'At most 15 MB')} />,
    );
    expect(screen.getByText('At most 15 MB')).toBeInTheDocument();
    rerender(<ErrorMessage error={new ApiError(500, ErrorCode.InternalError, 'stack trace')} />);
    expect(screen.queryByText('stack trace')).not.toBeInTheDocument();
  });

  it('lists validation problems with the field label', () => {
    const error = new ApiError(422, ErrorCode.InvalidInput, 'invalid', 'r', [
      { location: ['body', 'details', 'treatment'], message: 'Field required' },
    ]);
    render(<ErrorMessage error={error} />);
    expect(screen.getByText('Treatment: Field required')).toBeInTheDocument();
  });

  it('says when the daily AI limit ends', () => {
    const retryAt = '2026-12-28T00:00:00Z';
    const error = new ApiError(429, ErrorCode.AiDailyLimitReached, 'limit', 'r', [], retryAt);
    const { rerender } = render(<ErrorMessage error={error} />);
    expect(screen.getByRole('alert')).toHaveTextContent(
      strings.errors.dailyLimitUntil(formatDateTime(retryAt)),
    );
    rerender(<ErrorMessage error={new ApiError(429, ErrorCode.AiDailyLimitReached, 'limit')} />);
    expect(screen.getByRole('alert')).toHaveTextContent(
      strings.errors.byCode.AI_DAILY_LIMIT_REACHED,
    );
  });

  it('treats an unknown error as unexpected and offers a retry', async () => {
    const onRetry = vi.fn();
    render(<ErrorMessage error={new Error('boom')} onRetry={onRetry} />);
    expect(screen.getByRole('alert')).toHaveTextContent(strings.errors.unexpected);
    await userEvent.click(screen.getByRole('button', { name: strings.common.retry }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});

describe('FileDropzone', () => {
  it('passes chosen PDF files on', async () => {
    const onFiles = vi.fn();
    render(<FileDropzone label="Pick" multiple onFiles={onFiles} />);
    const file = pdfFile('bill.pdf');
    await userEvent.upload(screen.getByLabelText('Pick'), file);
    expect(onFiles).toHaveBeenCalledWith([file]);
  });

  it('refuses a file that is not a PDF', () => {
    const onFiles = vi.fn();
    render(<FileDropzone label="Pick" onFiles={onFiles} />);
    const image = new File(['x'], 'photo.png', { type: 'image/png' });
    fireEvent.change(screen.getByLabelText('Pick'), { target: { files: [image] } });
    expect(onFiles).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(strings.dropzone.onlyPdf('photo.png'));
  });

  it('accepts dropped PDF files', () => {
    const onFiles = vi.fn();
    render(<FileDropzone label="Pick" onFiles={onFiles} />);
    const file = pdfFile();
    const zone = screen.getByLabelText('Pick').parentElement;
    if (zone === null) throw new Error('dropzone not found');
    fireEvent.drop(zone, { dataTransfer: { files: [file] } });
    expect(onFiles).toHaveBeenCalledWith([file]);
  });
});

describe('FindingCard', () => {
  it('shows the reason, outcome, policy page and the rule status', () => {
    render(<FindingCard finding={finding()} />);
    expect(screen.getByText(strings.reasons.WAITING_PERIOD_NOT_COMPLETE)).toBeInTheDocument();
    expect(screen.getByText(strings.labels.checkOutcome.OPEN_CONDITION)).toBeInTheDocument();
    expect(screen.getByText('Policy, page 12, section “Waiting periods”')).toBeInTheDocument();
    expect(
      screen.getByText(
        `${strings.labels.ruleId.WAITING_PERIOD_INITIAL_MAX} (${strings.labels.ruleStatus.APPLIES_NOT_VERIFIED})`,
      ),
    ).toBeInTheDocument();
  });

  it('shows labelled details only, and hides keys without a label', () => {
    render(<FindingCard finding={finding()} />);
    expect(screen.getByText(strings.detailLabels['completed_months'] ?? '')).toBeInTheDocument();
    expect(screen.getByText('months')).toBeInTheDocument();
    expect(screen.queryByText('internal_key')).not.toBeInTheDocument();
  });

  it('marks findings that need confirmation and shows a deduction', () => {
    render(
      <FindingCard
        finding={finding({ requiresConfirmation: true, deduction: '2500.00', sources: [] })}
      />,
    );
    expect(screen.getByText(strings.finding.pleaseConfirm)).toBeInTheDocument();
    expect(screen.getByText(/2,500/)).toBeInTheDocument();
    expect(screen.getByText(strings.finding.noSources)).toBeInTheDocument();
  });
});
