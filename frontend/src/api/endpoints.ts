/** Every API path used by the frontend, relative to VITE_API_BASE_URL. */
export const endpoints = {
  health: '/health',
  policies: '/policies',
  cases: '/cases',
  caseById: (caseId: string) => `/cases/${encodeURIComponent(caseId)}`,
  caseChat: (caseId: string) => `/cases/${encodeURIComponent(caseId)}/chat`,
  conversation: (code: string) => `/chat/${encodeURIComponent(code)}`,
  plans: '/plans',
  planById: (planId: string) => `/plans/${encodeURIComponent(planId)}`,
  consistency: '/consistency',
  preClaim: '/preclaim',
  postClaim: '/postclaim',
} as const;

/** Multipart field names expected by the analysis endpoints (backend/app/api/routes/analysis.py). */
export const formFields = {
  policy: 'policy',
  policyId: 'policyId',
  documents: 'documents',
  documentTypes: 'documentTypes',
  details: 'details',
} as const;
