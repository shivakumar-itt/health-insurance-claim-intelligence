import { strings } from '../../strings';
import type { PlanDocument } from '../../types/api';
import { documentHref } from './documentHref';

interface PlanSourceLinkProps {
  documents: readonly PlanDocument[];
  documentKey: string;
  page: number;
}

/** Opens the insurer's document at the page a detail was read from. */
export function PlanSourceLink({ documents, documentKey, page }: PlanSourceLinkProps) {
  const document = documents.find((item) => item.key === documentKey);
  if (document === undefined) return null;
  return (
    <a
      className="plan-source"
      href={documentHref(document.url, page)}
      target="_blank"
      rel="noopener noreferrer"
    >
      {strings.plans.sourceIn(document.title, strings.common.page(page))}
      <span className="visually-hidden"> {strings.plans.opensNewTab}</span>
    </a>
  );
}
