import type { ReactNode } from 'react';

import { Icon, type IconName } from '../../components/Icon';
import { resultTone, type Tone } from '../../components/tones';
import { formatResult } from '../../strings/format';
import type { CaseResult } from '../../types/api';

const TONE_ICON = {
  success: 'check',
  warning: 'alert',
  danger: 'cross',
  neutral: 'question',
  info: 'info',
} as const satisfies Record<Tone, IconName>;

interface ResultHeroProps {
  title: string;
  treatment: string | null;
  resultLabel: string;
  result: CaseResult;
  /** Key figures shown next to the result. */
  children: ReactNode;
}

/** The top of a result page: what was analysed, the result, and the key figures. */
export function ResultHero({ title, treatment, resultLabel, result, children }: ResultHeroProps) {
  const tone = resultTone[result];
  return (
    <header className={`result-hero result-hero--${tone}`}>
      <div className="result-hero__heading">
        <h1>{title}</h1>
        {treatment && <p>{treatment}</p>}
      </div>
      <div className="result-hero__verdict">
        <span className="result-hero__icon">
          <Icon name={TONE_ICON[tone]} />
        </span>
        <div>
          <span className="tile__label">{resultLabel}</span>
          <strong className="result-hero__result">{formatResult(result)}</strong>
        </div>
      </div>
      <div className="result-hero__figures">{children}</div>
    </header>
  );
}
