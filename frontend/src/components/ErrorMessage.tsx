import { ApiError } from '../api/client';
import { strings } from '../strings';
import { formatDateTime } from '../strings/format';
import { ErrorCode, type ErrorDetail } from '../types/api';
import { Button } from './Button';
import './components.css';

/** Codes where the server's own message says exactly what to fix (it never holds personal data). */
const CODES_WITH_SERVER_MESSAGE: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.InvalidInput,
  ErrorCode.UnsupportedFileType,
  ErrorCode.FileTooLarge,
  ErrorCode.UnreadableDocument,
  ErrorCode.NotFound,
]);

/** The rejected field's name, from a validation location such as ["body", "details", "treatment"]. */
function fieldLabel(detail: ErrorDetail): string | null {
  const last = detail.location.at(-1);
  return typeof last === 'string' ? (strings.errors.inputFields[last] ?? null) : null;
}

function errorTitle(code: ErrorCode, retryAt: string | undefined): string {
  return code === ErrorCode.AiDailyLimitReached && retryAt !== undefined
    ? strings.errors.dailyLimitUntil(formatDateTime(retryAt))
    : strings.errors.byCode[code];
}

interface ErrorMessageProps {
  error: unknown;
  onRetry?: () => void;
}

/** A clear message for a failed request, mapped from the backend error code. */
export function ErrorMessage({ error, onRetry }: ErrorMessageProps) {
  const apiError = error instanceof ApiError ? error : null;
  const code = apiError?.code ?? ErrorCode.UnexpectedResponse;
  const title = errorTitle(code, apiError?.retryAt);
  const serverMessage =
    apiError !== null && CODES_WITH_SERVER_MESSAGE.has(code) && apiError.message !== title
      ? apiError.message
      : null;
  const details = apiError?.details ?? [];

  return (
    <div className="error-message" role="alert">
      <strong className="error-message__title">{title}</strong>
      {serverMessage !== null && details.length === 0 && (
        <p className="error-message__text">{serverMessage}</p>
      )}
      {details.length > 0 && (
        <>
          <p className="error-message__text">{strings.errors.fieldProblems}</p>
          <ul className="error-message__list">
            {details.map((detail, index) => {
              const label = fieldLabel(detail);
              return (
                <li key={index}>
                  {label === null ? detail.message : `${label}: ${detail.message}`}
                </li>
              );
            })}
          </ul>
        </>
      )}
      {apiError?.requestId && (
        <p className="error-message__reference">{strings.errors.requestId(apiError.requestId)}</p>
      )}
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          {strings.common.retry}
        </Button>
      )}
    </div>
  );
}
