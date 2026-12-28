import type { ReactNode } from 'react';

import { strings } from '../../strings';
import type { PlanSource } from '../../types/api';
import { documentHref } from '../plans/documentHref';

interface PlanSourceItemProps {
  source: PlanSource;
  children: ReactNode;
}

/** Opens the insurer's document at the page a statement comes from. */
export function PlanSourceItem({ source, children }: PlanSourceItemProps) {
  return (
    <a href={documentHref(source.url, source.page)} target="_blank" rel="noopener noreferrer">
      {children}
      <span className="visually-hidden"> {strings.plans.opensNewTab}</span>
    </a>
  );
}
