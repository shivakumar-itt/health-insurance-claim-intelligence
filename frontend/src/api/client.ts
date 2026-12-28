import { strings } from '../strings';
import {
  type AnalysisUpload,
  type CaseDetail,
  type CaseSummary,
  type ChatHistory,
  type ChatMessage,
  type ClaimPaper,
  type ConsistencyCheckResult,
  ErrorCode,
  type ErrorDetail,
  type ErrorResponse,
  type HealthResponse,
  type PlanList,
  type PlanPage,
  type PolicyOut,
  type PostClaimDetails,
  type PreClaimDetails,
} from '../types/api';
import { endpoints, formFields } from './endpoints';

/** Network status used when the request never reached the server. */
const NO_RESPONSE_STATUS = 0;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ErrorCode,
    message: string,
    readonly requestId?: string,
    readonly details: readonly ErrorDetail[] = [],
    readonly retryAt?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

function apiBaseUrl(): string {
  const value = import.meta.env.VITE_API_BASE_URL;
  if (!value) {
    throw new ApiError(
      NO_RESPONSE_STATUS,
      ErrorCode.ConfigurationError,
      strings.errors.missingApiBaseUrl,
    );
  }
  return value.replace(/\/+$/, '');
}

function isErrorResponse(body: unknown): body is ErrorResponse {
  return (
    typeof body === 'object' &&
    body !== null &&
    typeof (body as Partial<ErrorResponse>).code === 'string' &&
    typeof (body as Partial<ErrorResponse>).message === 'string'
  );
}

async function toApiError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  if (isErrorResponse(body)) {
    return new ApiError(
      response.status,
      body.code,
      body.message,
      body.requestId,
      body.details,
      body.retryAt,
    );
  }
  return new ApiError(response.status, ErrorCode.UnexpectedResponse, strings.errors.unexpected);
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/json');
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}${path}`, { ...init, headers });
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(NO_RESPONSE_STATUS, ErrorCode.NetworkError, strings.errors.network);
  }
  if (!response.ok) {
    throw await toApiError(response);
  }
  return response;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await send(path, init);
  return (await response.json()) as T;
}

async function requestNoContent(path: string, init: RequestInit): Promise<void> {
  await send(path, init);
}

function appendPapers(form: FormData, papers: readonly ClaimPaper[]): void {
  for (const paper of papers) {
    form.append(formFields.documents, paper.file, paper.file.name);
    form.append(formFields.documentTypes, paper.documentType);
  }
}

/** Multipart body for /preclaim and /postclaim. The browser sets the Content-Type boundary. */
function analysisForm<TDetails>(upload: AnalysisUpload<TDetails>): FormData {
  const form = new FormData();
  if (upload.policy.kind === 'upload') {
    form.append(formFields.policy, upload.policy.file, upload.policy.file.name);
  } else {
    form.append(formFields.policyId, upload.policy.policyId);
  }
  appendPapers(form, upload.documents);
  form.append(formFields.details, JSON.stringify(upload.details));
  return form;
}

function consistencyForm(papers: readonly ClaimPaper[]): FormData {
  const form = new FormData();
  appendPapers(form, papers);
  return form;
}

/** The single typed client for the backend API. */
export const api = {
  getHealth: () => request<HealthResponse>(endpoints.health),
  listPolicies: () => request<PolicyOut[]>(endpoints.policies),
  listCases: () => request<CaseSummary[]>(endpoints.cases),
  getCase: (caseId: string) => request<CaseDetail>(endpoints.caseById(caseId)),
  deleteCase: (caseId: string) =>
    requestNoContent(endpoints.caseById(caseId), { method: 'DELETE' }),
  getChat: (caseId: string) => request<ChatHistory>(endpoints.caseChat(caseId)),
  askQuestion: (caseId: string, question: string) =>
    request<ChatMessage>(endpoints.caseChat(caseId), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    }),
  getPlanChat: (code: string) => request<ChatHistory>(endpoints.conversation(code)),
  askAboutPlans: (code: string, question: string, planId: string | null) =>
    request<ChatMessage>(endpoints.conversation(code), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, planId }),
    }),
  clearPlanChat: (code: string) =>
    requestNoContent(endpoints.conversation(code), { method: 'DELETE' }),
  listPlans: () => request<PlanList>(endpoints.plans),
  getPlan: (planId: string) => request<PlanPage>(endpoints.planById(planId)),
  checkConsistency: (papers: readonly ClaimPaper[]) =>
    request<ConsistencyCheckResult>(endpoints.consistency, {
      method: 'POST',
      body: consistencyForm(papers),
    }),
  runPreClaim: (upload: AnalysisUpload<PreClaimDetails>) =>
    request<CaseDetail>(endpoints.preClaim, { method: 'POST', body: analysisForm(upload) }),
  runPostClaim: (upload: AnalysisUpload<PostClaimDetails>) =>
    request<CaseDetail>(endpoints.postClaim, { method: 'POST', body: analysisForm(upload) }),
};
