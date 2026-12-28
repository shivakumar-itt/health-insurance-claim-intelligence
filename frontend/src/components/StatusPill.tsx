import type { Tone } from './tones';
import './components.css';

interface StatusPillProps {
  tone: Tone;
  label: string;
}

/** A coloured, rounded status, e.g. a result band or a consistency status. */
export function StatusPill({ tone, label }: StatusPillProps) {
  return <span className={`status-pill status-pill--${tone}`}>{label}</span>;
}
