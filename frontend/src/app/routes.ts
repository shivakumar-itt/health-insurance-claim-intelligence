/** Every frontend route path, in one place. */
export const routePaths = {
  home: '/',
  preClaim: '/preclaim',
  consistency: '/preclaim/consistency',
  postClaim: '/postclaim',
  caseDetail: '/cases/:caseId',
  planDetail: '/plans/:planId',
} as const;

export function casePath(caseId: string): string {
  return `/cases/${encodeURIComponent(caseId)}`;
}

export function planPath(planId: string): string {
  return `/plans/${encodeURIComponent(planId)}`;
}
