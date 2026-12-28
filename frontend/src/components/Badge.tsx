import type { ReactNode } from 'react';

import type { Tone } from './tones';
import './components.css';

interface BadgeProps {
  tone?: Tone;
  children: ReactNode;
}

/** A small label, e.g. a finding type or "Please confirm". */
export function Badge({ tone = 'neutral', children }: BadgeProps) {
  return <span className={`badge badge--${tone}`}>{children}</span>;
}
