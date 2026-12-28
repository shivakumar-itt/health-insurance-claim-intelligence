/** Synthetic test data only: made-up names, ids and amounts. */
import type {
  AnalysisReport,
  CaseDetail,
  CaseSummary,
  ChatHistory,
  ChatMessage,
  ConsistencyOut,
  FindingOut,
  PlanAdvice,
  PlanList,
  PlanPage,
  PlanSource,
  PlanSummary,
  PolicyOut,
} from '../types/api';

export const POLICY_ID = 'a'.repeat(64);
export const CASE_ID = '11111111-1111-4111-8111-111111111111';

export function pdfFile(name = 'paper.pdf'): File {
  return new File(['%PDF-1.4 synthetic'], name, { type: 'application/pdf' });
}

export function finding(overrides: Partial<FindingOut> = {}): FindingOut {
  return {
    findingType: 'WAITING_PERIOD',
    outcome: 'OPEN_CONDITION',
    reason: 'WAITING_PERIOD_NOT_COMPLETE',
    sources: [{ kind: 'POLICY', documentType: 'POLICY', page: 12, section: 'Waiting periods' }],
    rulesApplied: [{ ruleId: 'WAITING_PERIOD_INITIAL_MAX', status: 'APPLIES_NOT_VERIFIED' }],
    deduction: null,
    requiresConfirmation: false,
    details: { completed_months: 10, required: 24, required_unit: 'MONTHS', internal_key: 'x' },
    explanation: null,
    ...overrides,
  };
}

export function consistencyRow(overrides: Partial<ConsistencyOut> = {}): ConsistencyOut {
  return {
    field: 'PATIENT_NAME',
    status: 'LIKELY_SAME',
    reason: 'VALUES_DIFFER_IN_FORM',
    similarity: 91.5,
    values: [
      {
        field: 'PATIENT_NAME',
        value: 'Asha Rao',
        source: { kind: 'DOCUMENT', documentType: 'HOSPITAL_BILL', page: 1, documentId: 'd1' },
      },
      {
        field: 'PATIENT_NAME',
        value: 'A. Rao',
        source: { kind: 'DOCUMENT', documentType: 'DISCHARGE_SUMMARY', page: 2, documentId: 'd2' },
      },
    ],
    ...overrides,
  };
}

function baseReport(overrides: Partial<AnalysisReport>): AnalysisReport {
  return {
    caseId: CASE_ID,
    stage: 'PRE_CLAIM',
    result: 'UNCERTAIN',
    rulesVersion: '2026.1',
    configVersion: '1',
    unverifiedRules: ['WAITING_PERIOD_INITIAL_MAX'],
    findings: [finding()],
    consistency: [consistencyRow()],
    checklist: [
      {
        code: 'ID_PROOF',
        text: 'Photo ID of the patient',
        documentType: 'ID_PROOF',
        provided: false,
      },
      { code: 'DOCTOR_ADVICE', text: 'Doctor’s advice note', documentType: null, provided: null },
    ],
    alerts: [{ code: 'WAITING_PERIOD_NOT_COMPLETE', text: 'Waiting period not complete' }],
    missingEvidence: [],
    nextSteps: [{ code: 'ASK_INSURER', text: 'Ask the insurer for pre-authorisation' }],
    payableEstimate: { claimed: '100000.00', deductionsTotal: '12500.00', payable: '87500.00' },
    policyTermsNotFound: ['SUB_LIMIT'],
    insurerReason: null,
    letterAudit: [],
    grievanceDraft: null,
    ...overrides,
  };
}

export function preClaimReport(overrides: Partial<AnalysisReport> = {}): AnalysisReport {
  return baseReport(overrides);
}

export function postClaimReport(overrides: Partial<AnalysisReport> = {}): AnalysisReport {
  return baseReport({
    stage: 'POST_CLAIM',
    result: 'GROUNDS_TO_CHALLENGE',
    findings: [finding({ explanation: 'Your policy says the waiting period is 24 months.' })],
    consistency: [],
    checklist: [],
    alerts: [],
    payableEstimate: null,
    policyTermsNotFound: [],
    insurerReason: 'Claim rejected under the initial waiting period clause.',
    letterAudit: [
      {
        text: 'The treatment falls in the waiting period.',
        source: { kind: 'DOCUMENT', documentType: 'REJECTION_LETTER', page: 1, documentId: 'l1' },
        basis: 'WAITING_PERIOD',
        citedClause: '4.1',
        status: 'CONTRADICTED',
        clauseSource: { kind: 'POLICY', documentType: 'POLICY', page: 7 },
      },
    ],
    grievanceDraft: 'To the Grievance Officer,\nI ask you to review my claim.',
    ...overrides,
  });
}

export function caseDetail(overrides: Partial<CaseDetail> = {}): CaseDetail {
  return {
    id: CASE_ID,
    stage: 'PRE_CLAIM',
    status: 'ANALYSED',
    createdAt: '2026-12-01T10:30:00Z',
    treatment: 'Cataract surgery',
    result: 'UNCERTAIN',
    policyId: POLICY_ID,
    documentCount: 2,
    treatmentDate: '2026-12-20',
    documents: [
      { id: 'p1', documentType: 'POLICY', fileName: 'policy.pdf', pageCount: 32 },
      { id: 'd1', documentType: 'HOSPITAL_BILL', fileName: 'bill.pdf', pageCount: 2 },
    ],
    report: preClaimReport(),
    ...overrides,
  };
}

export function caseSummary(overrides: Partial<CaseSummary> = {}): CaseSummary {
  return {
    id: CASE_ID,
    stage: 'PRE_CLAIM',
    status: 'ANALYSED',
    createdAt: '2026-12-01T10:30:00Z',
    treatment: 'Cataract surgery',
    result: 'LIKELY',
    policyId: POLICY_ID,
    documentCount: 3,
    ...overrides,
  };
}

export function storedPolicy(overrides: Partial<PolicyOut> = {}): PolicyOut {
  return {
    policyId: POLICY_ID,
    fileName: 'sample-policy.pdf',
    pageCount: 32,
    lastUsedAt: '2026-12-01T10:30:00Z',
    ...overrides,
  };
}

export function chatMessage(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    question: 'Why did I get this result?',
    outcome: 'ANSWERED',
    answer: 'The waiting period is not complete.',
    sources: [{ kind: 'POLICY', documentType: 'POLICY', page: 12, section: 'Waiting periods' }],
    planSources: [],
    advice: null,
    createdAt: '2026-01-05T10:00:00Z',
    ...overrides,
  };
}

export function planAdvice(overrides: Partial<PlanAdvice> = {}): PlanAdvice {
  return {
    question: null,
    people: [],
    cover: null,
    budget: null,
    illness: null,
    plans: [],
    fitting: 0,
    ruledOutBy: null,
    ...overrides,
  };
}

export function planSource(page: number | null = 3): PlanSource {
  return {
    planId: 'example-care',
    plan: 'Example Care',
    insurer: 'Example Insurer',
    document: 'Prospectus',
    url: 'https://insurer.example/a.pdf',
    page,
  };
}

export function chatHistory(...messages: ChatMessage[]): ChatHistory {
  return { messages, questionMaxChars: 100 };
}

export function planSummary(overrides: Partial<PlanSummary> = {}): PlanSummary {
  return {
    id: 'example-care',
    insurer: 'Example Insurer',
    name: 'Example Care',
    covers: [500_000, 1_000_000, 10_000_000],
    families: ['INDIVIDUAL', 'FAMILY'],
    waiting: { label: 'Existing illnesses', value: '24 months' },
    highlights: [{ label: 'Bonus', value: '10% a year' }],
    price: {
      amount: 7500,
      cover: 1_000_000,
      age: 30,
      label: 'All India',
      appliesTo: 'One person',
      gstIncluded: false,
    },
    checkedAt: '2026-12-01T10:30:00Z',
    outdated: false,
    ...overrides,
  };
}

export function planList(...plans: PlanSummary[]): PlanList {
  return {
    plans,
    coverOptions: [500_000, 10_000_000],
    familyOptions: [
      { code: 'INDIVIDUAL', label: 'One person' },
      { code: 'FAMILY', label: 'Family on one policy' },
    ],
  };
}

export function planPage(overrides: Partial<PlanPage> = {}): PlanPage {
  return {
    plan: planSummary(),
    uins: ['EXAHLIP26001V012526'],
    documents: [{ key: 'sheet', title: 'Information sheet', url: 'https://insurer.example/a.pdf' }],
    groups: [
      {
        title: 'Waiting periods',
        details: [
          {
            label: 'Existing illnesses',
            facts: [
              { value: '24 months', quote: 'A wait of 24 months.', document: 'sheet', page: 3 },
            ],
          },
          { label: 'First waiting period', facts: [] },
        ],
      },
    ],
    priceTables: [
      {
        label: 'All India',
        appliesTo: 'One person',
        gstIncluded: false,
        document: 'sheet',
        page: 9,
        covers: [500_000, 1_000_000],
        rows: [
          { ageFrom: 0, ageTo: 40, amounts: [5000, 7500] },
          { ageFrom: 41, ageTo: null, amounts: [9000, null] },
        ],
      },
      {
        label: 'Large cities',
        appliesTo: 'One person',
        gstIncluded: true,
        document: 'sheet',
        page: 10,
        covers: [500_000],
        rows: [{ ageFrom: 0, ageTo: null, amounts: [6100] }],
      },
    ],
    ...overrides,
  };
}
