import { strings } from '../../strings';

/** Whether a price has GST in it, or that the document does not say. */
export function gstText(included: boolean | null): string {
  if (included === null) return strings.plans.gstNotStated;
  return included ? strings.plans.gstIncluded : strings.plans.gstExcluded;
}
