import type { PlanSummary } from '../../types/api';

export interface PlanFilters {
  search: string;
  insurer: string;
  cover: string;
  family: string;
  pricedOnly: boolean;
}

export const NO_FILTERS: PlanFilters = {
  search: '',
  insurer: '',
  cover: '',
  family: '',
  pricedOnly: false,
};

/** An empty filter matches every plan; a plan that does not state the detail never matches. */
export function filterPlans(plans: readonly PlanSummary[], filters: PlanFilters): PlanSummary[] {
  const words = filters.search.toLowerCase().split(/\s+/).filter(Boolean);
  return plans.filter((plan) => {
    const text = `${plan.insurer} ${plan.name}`.toLowerCase();
    return (
      words.every((word) => text.includes(word)) &&
      (filters.insurer === '' || plan.insurer === filters.insurer) &&
      (filters.cover === '' || plan.covers.some((cover) => cover >= Number(filters.cover))) &&
      (filters.family === '' || plan.families.includes(filters.family)) &&
      (!filters.pricedOnly || plan.price !== null)
    );
  });
}
