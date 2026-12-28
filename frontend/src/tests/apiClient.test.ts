import { describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { endpoints, formFields } from '../api/endpoints';
import { strings } from '../strings';
import { ErrorCode, type HealthResponse } from '../types/api';
import { CASE_ID, caseDetail, chatMessage, pdfFile, POLICY_ID } from './fixtures';

const BASE = import.meta.env.VITE_API_BASE_URL;

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function sentBody(fetchMock: { mock: { calls: unknown[][] } }): FormData {
  const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
  return init.body as FormData;
}

describe('api client', () => {
  it('calls the configured base URL and returns typed JSON', async () => {
    const health: HealthResponse = {
      status: 'OK',
      version: '0.1.0',
      environment: 'test',
      components: { database: 'UP' },
    };
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse(200, health));

    await expect(api.getHealth()).resolves.toEqual(health);
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}${endpoints.health}`,
      expect.objectContaining({ headers: expect.any(Headers) as Headers }),
    );
  });

  it('maps a backend error body, with field details, to ApiError', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(422, {
        code: 'INVALID_INPUT',
        message: 'The request is invalid.',
        requestId: 'r1',
        details: [{ location: ['body', 'details', 'treatment'], message: 'Field required' }],
      }),
    );

    const error = await api.getCase(CASE_ID).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 422,
      code: ErrorCode.InvalidInput,
      requestId: 'r1',
      details: [{ location: ['body', 'details', 'treatment'], message: 'Field required' }],
    });
  });

  it('maps a non-JSON error to UNEXPECTED_RESPONSE', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('<html>', { status: 502 }));

    await expect(api.getHealth()).rejects.toMatchObject({
      status: 502,
      code: ErrorCode.UnexpectedResponse,
      message: strings.errors.unexpected,
    });
  });

  it('maps a network failure to NETWORK_ERROR', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));

    await expect(api.getHealth()).rejects.toMatchObject({
      status: 0,
      code: ErrorCode.NetworkError,
      message: strings.errors.network,
    });
  });

  it('deletes a case and accepts an empty 204 response', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response(null, { status: 204 }));

    await expect(api.deleteCase(CASE_ID)).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/cases/${CASE_ID}`,
      expect.objectContaining({ method: 'DELETE' }),
    );
  });

  it('sends a chat question as JSON to its case', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse(201, chatMessage()));
    await expect(api.askQuestion(CASE_ID, 'Why?')).resolves.toEqual(chatMessage());
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe(`${BASE}${endpoints.caseChat(CASE_ID)}`);
    expect(init?.method).toBe('POST');
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json');
    expect(init?.body).toBe('{"question":"Why?"}');
  });

  it('sends a question about plans with the plan in view, and deletes the conversation', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse(201, chatMessage()))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.askAboutPlans('code-1', 'Any waiting period?', 'example-care');
    expect(fetchMock).toHaveBeenLastCalledWith(
      `${BASE}/chat/code-1`,
      expect.objectContaining({
        method: 'POST',
        body: '{"question":"Any waiting period?","planId":"example-care"}',
      }),
    );
    await api.clearPlanChat('code-1');
    expect(fetchMock).toHaveBeenLastCalledWith(
      `${BASE}/chat/code-1`,
      expect.objectContaining({ method: 'DELETE' }),
    );
  });

  it('sends a pre-claim analysis as multipart with a stored policy id', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse(201, caseDetail()));
    const bill = pdfFile('bill.pdf');
    const summary = pdfFile('summary.pdf');

    await api.runPreClaim({
      policy: { kind: 'stored', policyId: POLICY_ID },
      documents: [
        { file: bill, documentType: 'HOSPITAL_BILL' },
        { file: summary, documentType: 'DISCHARGE_SUMMARY' },
      ],
      details: { treatment: 'Cataract surgery', estimatedCost: '45000' },
    });

    expect(fetchMock.mock.calls[0]?.[0]).toBe(`${BASE}${endpoints.preClaim}`);
    const body = sentBody(fetchMock);
    expect(body.get(formFields.policyId)).toBe(POLICY_ID);
    expect(body.get(formFields.policy)).toBeNull();
    expect(body.getAll(formFields.documents).map((file) => (file as File).name)).toEqual([
      'bill.pdf',
      'summary.pdf',
    ]);
    expect(body.getAll(formFields.documentTypes)).toEqual(['HOSPITAL_BILL', 'DISCHARGE_SUMMARY']);
    expect(JSON.parse(body.get(formFields.details) as string)).toEqual({
      treatment: 'Cataract surgery',
      estimatedCost: '45000',
    });
  });

  it('sends an uploaded policy file for a post-claim analysis', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse(201, caseDetail({ stage: 'POST_CLAIM' })));

    await api.runPostClaim({
      policy: { kind: 'upload', file: pdfFile('policy.pdf') },
      documents: [{ file: pdfFile('letter.pdf'), documentType: 'REJECTION_LETTER' }],
      details: {},
    });

    const body = sentBody(fetchMock);
    expect((body.get(formFields.policy) as File).name).toBe('policy.pdf');
    expect(body.get(formFields.policyId)).toBeNull();
    expect(body.getAll(formFields.documentTypes)).toEqual(['REJECTION_LETTER']);
    expect(body.get(formFields.details)).toBe('{}');
  });
});
