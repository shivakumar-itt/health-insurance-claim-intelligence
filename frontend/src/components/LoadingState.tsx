import { strings } from '../strings';
import './components.css';

interface LoadingStateProps {
  label?: string;
}

export function LoadingState({ label = strings.common.loading }: LoadingStateProps) {
  return (
    <p className="loading-state" role="status" aria-live="polite">
      <span className="loading-state__spinner" aria-hidden="true" />
      {label}
    </p>
  );
}
