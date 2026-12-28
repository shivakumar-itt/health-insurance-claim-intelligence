import { strings } from '../../strings';
import { formatCover } from '../../strings/format';

/** "₹5 lakh to ₹1 crore", one amount, or that the document does not state it. */
export function coverText(covers: readonly number[]): string {
  const [lowest] = covers;
  const highest = covers.at(-1);
  if (lowest === undefined || highest === undefined) return strings.plans.notStated;
  if (lowest === highest) return formatCover(lowest);
  return strings.plans.coverRange(formatCover(lowest), formatCover(highest));
}
