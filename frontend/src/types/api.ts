/**
 * Types mirroring the backend API schemas (backend/app/api/schemas, backend/app/services/report.py
 * and backend/app/domain/enums.py). camelCase on the wire. Keep in step with the backend.
 */

/** Mirrors backend app.core.errors.ErrorCode, plus client-side codes. */
export const ErrorCode = {
  NotFound: 'NOT_FOUND',
  InvalidInput: 'INVALID_INPUT',
  UnsupportedFileType: 'UNSUPPORTED_FILE_TYPE',
  FileTooLarge: 'FILE_TOO_LARGE',
  UnreadableDocument: 'UNREADABLE_DOCUMENT',
  Conflict: 'CONFLICT',
  RuleNotVerified: 'RULE_NOT_VERIFIED',
  ExternalServiceUnavailable: 'EXTERNAL_SERVICE_UNAVAILABLE',
  RateLimited: 'RATE_LIMITED',
  AiDailyLimitReached: 'AI_DAILY_LIMIT_REACHED',
  AiCreditsExhausted: 'AI_CREDITS_EXHAUSTED',
  InvalidModelOutput: 'INVALID_MODEL_OUTPUT',
  ConfigurationError: 'CONFIGURATION_ERROR',
  InternalError: 'INTERNAL_ERROR',
  // Client-side only
  NetworkError: 'NETWORK_ERROR',
  UnexpectedResponse: 'UNEXPECTED_RESPONSE',
} as const;
export type ErrorCode = (typeof ErrorCode)[keyof typeof ErrorCode];

export interface ErrorDetail {
  location: (string | number)[];
  message: string;
}

export interface ErrorResponse {
  code: ErrorCode;
  message: string;
  requestId: string;
  details?: ErrorDetail[];
  /** When trying again can work (ISO date and time), if that is known. */
  retryAt?: string;
}

// ------------------------------------------------------------------ health

export const OverallStatus = { Ok: 'OK', Degraded: 'DEGRADED' } as const;
export type OverallStatus = (typeof OverallStatus)[keyof typeof OverallStatus];

export const ComponentStatus = { Up: 'UP', Down: 'DOWN' } as const;
export type ComponentStatus = (typeof ComponentStatus)[keyof typeof ComponentStatus];

export interface HealthResponse {
  status: OverallStatus;
  version: string;
  environment: string;
  components: Record<string, ComponentStatus>;
}

// ------------------------------------------------------------------ enums

export const CaseStage = { PreClaim: 'PRE_CLAIM', PostClaim: 'POST_CLAIM' } as const;
export type CaseStage = (typeof CaseStage)[keyof typeof CaseStage];

export const CaseStatus = { Created: 'CREATED', Analysed: 'ANALYSED', Failed: 'FAILED' } as const;
export type CaseStatus = (typeof CaseStatus)[keyof typeof CaseStatus];

export const DocumentType = {
  Policy: 'POLICY',
  RejectionLetter: 'REJECTION_LETTER',
  HospitalBill: 'HOSPITAL_BILL',
  DischargeSummary: 'DISCHARGE_SUMMARY',
  IdProof: 'ID_PROOF',
  ClaimForm: 'CLAIM_FORM',
  Other: 'OTHER',
} as const;
export type DocumentType = (typeof DocumentType)[keyof typeof DocumentType];

export const SourceKind = { Policy: 'POLICY', Document: 'DOCUMENT' } as const;
export type SourceKind = (typeof SourceKind)[keyof typeof SourceKind];

export const Likelihood = {
  Likely: 'LIKELY',
  Uncertain: 'UNCERTAIN',
  Unlikely: 'UNLIKELY',
  CannotEstimate: 'CANNOT_ESTIMATE',
} as const;
export type Likelihood = (typeof Likelihood)[keyof typeof Likelihood];

export const PostClaimResult = {
  AppearsJustified: 'APPEARS_JUSTIFIED',
  GroundsToChallenge: 'GROUNDS_TO_CHALLENGE',
  CannotAssess: 'CANNOT_ASSESS',
} as const;
export type PostClaimResult = (typeof PostClaimResult)[keyof typeof PostClaimResult];

export type CaseResult = Likelihood | PostClaimResult;

export const ConsistencyStatus = {
  Consistent: 'CONSISTENT',
  LikelySame: 'LIKELY_SAME',
  Mismatch: 'MISMATCH',
  CannotVerify: 'CANNOT_VERIFY',
} as const;
export type ConsistencyStatus = (typeof ConsistencyStatus)[keyof typeof ConsistencyStatus];

export const LetterAuditStatus = {
  Supported: 'SUPPORTED',
  Contradicted: 'CONTRADICTED',
  CannotVerify: 'CANNOT_VERIFY',
} as const;
export type LetterAuditStatus = (typeof LetterAuditStatus)[keyof typeof LetterAuditStatus];

export const CheckOutcome = {
  Satisfied: 'SATISFIED',
  Blocking: 'BLOCKING',
  OpenCondition: 'OPEN_CONDITION',
  MissingInformation: 'MISSING_INFORMATION',
  NotAssessable: 'NOT_ASSESSABLE',
  NotApplicable: 'NOT_APPLICABLE',
} as const;
export type CheckOutcome = (typeof CheckOutcome)[keyof typeof CheckOutcome];

export const RuleStatus = {
  AppliesVerified: 'APPLIES_VERIFIED',
  AppliesNotVerified: 'APPLIES_NOT_VERIFIED',
  DoesNotApply: 'DOES_NOT_APPLY',
  ApplicabilityUnknown: 'APPLICABILITY_UNKNOWN',
} as const;
export type RuleStatus = (typeof RuleStatus)[keyof typeof RuleStatus];

export const RuleId = {
  WaitingPeriodInitialMax: 'WAITING_PERIOD_INITIAL_MAX',
  WaitingPeriodSpecificIllnessMax: 'WAITING_PERIOD_SPECIFIC_ILLNESS_MAX',
  WaitingPeriodPreExistingDiseaseMax: 'WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX',
  MoratoriumPeriod: 'MORATORIUM_PERIOD',
  ProportionateDeductionExemptCategories: 'PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES',
} as const;
export type RuleId = (typeof RuleId)[keyof typeof RuleId];

export const RejectionBasis = {
  PolicyNotActive: 'POLICY_NOT_ACTIVE',
  WaitingPeriod: 'WAITING_PERIOD',
  PreExistingDisease: 'PRE_EXISTING_DISEASE',
  NonDisclosure: 'NON_DISCLOSURE',
  Exclusion: 'EXCLUSION',
  SumInsuredExhausted: 'SUM_INSURED_EXHAUSTED',
  Other: 'OTHER',
} as const;
export type RejectionBasis = (typeof RejectionBasis)[keyof typeof RejectionBasis];

export const FieldName = {
  PatientName: 'PATIENT_NAME',
  PolicyholderName: 'POLICYHOLDER_NAME',
  PolicyNumber: 'POLICY_NUMBER',
  HospitalName: 'HOSPITAL_NAME',
  AdmissionDate: 'ADMISSION_DATE',
  DischargeDate: 'DISCHARGE_DATE',
  LengthOfStayDays: 'LENGTH_OF_STAY_DAYS',
  Diagnosis: 'DIAGNOSIS',
  Treatment: 'TREATMENT',
  TotalAmount: 'TOTAL_AMOUNT',
  PolicyStartDate: 'POLICY_START_DATE',
  PolicyEndDate: 'POLICY_END_DATE',
} as const;
export type FieldName = (typeof FieldName)[keyof typeof FieldName];

export const PolicyTermName = {
  ContinuousCoverSince: 'CONTINUOUS_COVER_SINCE',
  SumInsured: 'SUM_INSURED',
  RoomRentLimitPerDay: 'ROOM_RENT_LIMIT_PER_DAY',
  CoPaymentPercent: 'CO_PAYMENT_PERCENT',
  SubLimit: 'SUB_LIMIT',
  InitialWaitingPeriod: 'INITIAL_WAITING_PERIOD',
  SpecificIllnessWaitingPeriod: 'SPECIFIC_ILLNESS_WAITING_PERIOD',
  PreExistingDiseaseWaitingPeriod: 'PRE_EXISTING_DISEASE_WAITING_PERIOD',
} as const;
export type PolicyTermName = (typeof PolicyTermName)[keyof typeof PolicyTermName];

export const FindingType = {
  PolicyStatus: 'POLICY_STATUS',
  CoverageContinuity: 'COVERAGE_CONTINUITY',
  WaitingPeriod: 'WAITING_PERIOD',
  Moratorium: 'MORATORIUM',
  Exclusion: 'EXCLUSION',
  SumInsured: 'SUM_INSURED',
  SubLimit: 'SUB_LIMIT',
  RoomRent: 'ROOM_RENT',
  CoPayment: 'CO_PAYMENT',
  NonPayableItems: 'NON_PAYABLE_ITEMS',
  PayableEstimate: 'PAYABLE_ESTIMATE',
  DocumentConsistency: 'DOCUMENT_CONSISTENCY',
} as const;
export type FindingType = (typeof FindingType)[keyof typeof FindingType];

export const ReasonCode = {
  TreatmentDateMissing: 'TREATMENT_DATE_MISSING',
  PolicyPeriodMissing: 'POLICY_PERIOD_MISSING',
  PolicyActiveOnTreatmentDate: 'POLICY_ACTIVE_ON_TREATMENT_DATE',
  TreatmentBeforePolicyStart: 'TREATMENT_BEFORE_POLICY_START',
  TreatmentAfterPolicyEnd: 'TREATMENT_AFTER_POLICY_END',
  CoverageBreakRecorded: 'COVERAGE_BREAK_RECORDED',
  PortedCoverageRecorded: 'PORTED_COVERAGE_RECORDED',
  ContinuousCoverStartMissing: 'CONTINUOUS_COVER_START_MISSING',
  WaitingPeriodApplicabilityUnknown: 'WAITING_PERIOD_APPLICABILITY_UNKNOWN',
  WaitingPeriodDoesNotApply: 'WAITING_PERIOD_DOES_NOT_APPLY',
  WaitingPeriodLiftedForAccident: 'WAITING_PERIOD_LIFTED_FOR_ACCIDENT',
  WaitingPeriodComplete: 'WAITING_PERIOD_COMPLETE',
  WaitingPeriodNotComplete: 'WAITING_PERIOD_NOT_COMPLETE',
  WaitingPeriodCappedByRule: 'WAITING_PERIOD_CAPPED_BY_RULE',
  WaitingPeriodDependsOnUnverifiedRule: 'WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE',
  WaitingPeriodDependsOnCoverageBreak: 'WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK',
  MoratoriumNotRelevant: 'MORATORIUM_NOT_RELEVANT',
  MoratoriumReached: 'MORATORIUM_REACHED',
  MoratoriumNotReached: 'MORATORIUM_NOT_REACHED',
  MoratoriumFraudException: 'MORATORIUM_FRAUD_EXCEPTION',
  RuleNotVerified: 'RULE_NOT_VERIFIED',
  RuleApplicabilityUnknown: 'RULE_APPLICABILITY_UNKNOWN',
  RuleDoesNotApply: 'RULE_DOES_NOT_APPLY',
  ExclusionApplies: 'EXCLUSION_APPLIES',
  ExclusionMayApply: 'EXCLUSION_MAY_APPLY',
  SumInsuredExhausted: 'SUM_INSURED_EXHAUSTED',
  AmountExceedsSumInsured: 'AMOUNT_EXCEEDS_SUM_INSURED',
  WithinSumInsured: 'WITHIN_SUM_INSURED',
  SubLimitExceeded: 'SUB_LIMIT_EXCEEDED',
  RoomRentExceedsLimit: 'ROOM_RENT_EXCEEDS_LIMIT',
  RoomRentProportionateDeductionPossible: 'ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE',
  CoPaymentApplies: 'CO_PAYMENT_APPLIES',
  NonPayableItemsPresent: 'NON_PAYABLE_ITEMS_PRESENT',
  ClaimAmountMissing: 'CLAIM_AMOUNT_MISSING',
  RoomRentDetailsMissing: 'ROOM_RENT_DETAILS_MISSING',
  ValuesAgree: 'VALUES_AGREE',
  ValuesDifferInForm: 'VALUES_DIFFER_IN_FORM',
  ValuesConflict: 'VALUES_CONFLICT',
  ValueMissingInADocument: 'VALUE_MISSING_IN_A_DOCUMENT',
  TextDiffersNeedsReview: 'TEXT_DIFFERS_NEEDS_REVIEW',
  StayLengthDisagreesWithDates: 'STAY_LENGTH_DISAGREES_WITH_DATES',
  DateOutsidePolicyPeriod: 'DATE_OUTSIDE_POLICY_PERIOD',
} as const;
export type ReasonCode = (typeof ReasonCode)[keyof typeof ReasonCode];

// ------------------------------------------------------------------ report

/** A decimal amount, sent as a string so no precision is lost (e.g. "12500.00"). */
export type DecimalString = string;
/** An ISO 8601 date (YYYY-MM-DD). */
export type IsoDate = string;
/** An ISO 8601 date-time in UTC. */
export type IsoDateTime = string;

export interface SourceOut {
  kind: SourceKind;
  documentType: DocumentType;
  page: number;
  documentId?: string | null;
  section?: string | null;
}

export interface AppliedRuleOut {
  ruleId: RuleId;
  status: RuleStatus;
}

export type DetailValue = string | number | boolean | null;

export interface FindingOut {
  findingType: FindingType;
  outcome: CheckOutcome;
  reason: ReasonCode;
  sources: SourceOut[];
  rulesApplied: AppliedRuleOut[];
  deduction: DecimalString | null;
  requiresConfirmation: boolean;
  details: Record<string, DetailValue>;
  explanation: string | null;
}

export interface FieldValueOut {
  field: FieldName;
  value: string | null;
  source: SourceOut;
}

export interface ConsistencyOut {
  field: FieldName;
  status: ConsistencyStatus;
  reason: ReasonCode;
  similarity: number | null;
  values: FieldValueOut[];
}

export interface ChecklistItemOut {
  code: string;
  text: string;
  documentType: DocumentType | null;
  /** null: not something uploaded to this tool. */
  provided: boolean | null;
}

export interface GuidanceOut {
  code: string;
  text: string;
}

export interface PayableOut {
  claimed: DecimalString;
  deductionsTotal: DecimalString;
  payable: DecimalString;
}

export interface LetterStatementOut {
  text: string;
  source: SourceOut;
  basis: RejectionBasis;
  citedClause: string | null;
  status: LetterAuditStatus;
  clauseSource: SourceOut | null;
}

export interface AnalysisReport {
  caseId: string;
  stage: CaseStage;
  result: CaseResult;
  rulesVersion: string;
  configVersion: string;
  unverifiedRules: RuleId[];
  findings: FindingOut[];
  consistency: ConsistencyOut[];
  checklist: ChecklistItemOut[];
  alerts: GuidanceOut[];
  missingEvidence: GuidanceOut[];
  nextSteps: GuidanceOut[];
  payableEstimate: PayableOut | null;
  policyTermsNotFound: PolicyTermName[];
  insurerReason: string | null;
  letterAudit: LetterStatementOut[];
  grievanceDraft: string | null;
}

export interface ConsistencyReport {
  results: ConsistencyOut[];
  findings: FindingOut[];
}

export interface CheckedDocumentOut {
  documentId: string;
  documentType: DocumentType;
  fileName: string;
}

export interface ConsistencyCheckResult {
  documents: CheckedDocumentOut[];
  report: ConsistencyReport;
}

// ------------------------------------------------------------------ cases and policies

export interface DocumentOut {
  id: string;
  documentType: DocumentType;
  fileName: string;
  pageCount: number | null;
}

export interface CaseSummary {
  id: string;
  stage: CaseStage;
  status: CaseStatus;
  createdAt: IsoDateTime;
  treatment: string | null;
  result: CaseResult | null;
  policyId: string | null;
  documentCount: number;
}

export interface CaseDetail extends CaseSummary {
  treatmentDate: IsoDate | null;
  documents: DocumentOut[];
  report: AnalysisReport | null;
}

export interface PolicyOut {
  policyId: string;
  fileName: string;
  pageCount: number | null;
  lastUsedAt: IsoDateTime;
}

// ------------------------------------------------------------------ requests

/** Mirrors backend PreClaimDetailsIn. Amounts are decimal strings. */
export interface PreClaimDetails {
  treatment: string;
  plannedDate?: IsoDate;
  estimatedCost?: DecimalString;
  roomRentPerDay?: DecimalString;
  stayDays?: number;
  preExistingCondition?: boolean | null;
  accident?: boolean;
  nonDisclosureConcern?: boolean;
}

/** Mirrors backend PostClaimDetailsIn. */
export interface PostClaimDetails {
  treatment?: string;
  preExistingCondition?: boolean | null;
  roomRentPerDay?: DecimalString;
}

/** The policy for an analysis: a new upload, or a stored policy's id. */
export type PolicyChoice = { kind: 'upload'; file: File } | { kind: 'stored'; policyId: string };

export interface ClaimPaper {
  file: File;
  documentType: DocumentType;
}

export interface AnalysisUpload<TDetails> {
  policy: PolicyChoice;
  documents: ClaimPaper[];
  details: TDetails;
}

/* Questions about a finished analysis */

export const ChatOutcome = {
  Answered: 'ANSWERED',
  NotInCase: 'NOT_IN_CASE',
  NewAnalysisNeeded: 'NEW_ANALYSIS_NEEDED',
  Advice: 'ADVICE',
  SmallTalk: 'SMALL_TALK',
  Explained: 'EXPLAINED',
  OffTopic: 'OFF_TOPIC',
  Unclear: 'UNCLEAR',
  Unsafe: 'UNSAFE',
  Urgent: 'URGENT',
  Greeting: 'GREETING',
  GreetingNoPlans: 'GREETING_NO_PLANS',
  GreetingClaim: 'GREETING_CLAIM',
  NotInPlans: 'NOT_IN_PLANS',
  PlanChoice: 'PLAN_CHOICE',
  NeedsClaim: 'NEEDS_CLAIM',
  PlanList: 'PLAN_LIST',
  NoPlans: 'NO_PLANS',
  NotConfirmed: 'NOT_CONFIRMED',
  AskNeeds: 'ASK_NEEDS',
  Suggested: 'SUGGESTED',
  NoPlanFits: 'NO_PLAN_FITS',
} as const;
export type ChatOutcome = (typeof ChatOutcome)[keyof typeof ChatOutcome];

/** Where an answer about a plan comes from; without a page, the document as a whole. */
export interface PlanSource {
  planId: string;
  plan: string;
  insurer: string;
  document: string;
  url: string;
  page: number | null;
}

export const PersonKind = { Adult: 'ADULT', Child: 'CHILD' } as const;
export type PersonKind = (typeof PersonKind)[keyof typeof PersonKind];

export const SuggestionRule = {
  Ages: 'AGES',
  Cover: 'COVER',
  Family: 'FAMILY',
  Budget: 'BUDGET',
  IllnessWait: 'ILLNESS_WAIT',
  Preference: 'PREFERENCE',
} as const;
export type SuggestionRule = (typeof SuggestionRule)[keyof typeof SuggestionRule];

export const CheckResult = {
  Fits: 'FITS',
  Watch: 'WATCH',
  NotChecked: 'NOT_CHECKED',
  RuledOut: 'RULED_OUT',
} as const;
export type CheckResult = (typeof CheckResult)[keyof typeof CheckResult];

export interface SuggestionCheck {
  rule: SuggestionRule;
  result: CheckResult;
  /** The name of a preference, or the areas where the price is within the budget. */
  label: string | null;
  /** The insurer's own words. */
  words: string | null;
  source: PlanSource | null;
}

export interface SuggestedPrice {
  area: string;
  /** Rupees a year for everyone the visitor named. */
  amount: number;
  /** null: the document does not say. */
  gstIncluded: boolean | null;
  source: PlanSource;
}

export interface SuggestedPlan {
  planId: string;
  plan: string;
  insurer: string;
  cover: number | null;
  prices: SuggestedPrice[];
  checks: SuggestionCheck[];
}

/** The next question, or the plans that fit; null needs were not told. */
export interface PlanAdvice {
  question: string | null;
  people: { kind: PersonKind; age: number | null }[];
  cover: number | null;
  budget: number | null;
  illness: boolean | null;
  plans: SuggestedPlan[];
  fitting: number;
  /** When no plan fits: what left out the most plans. */
  ruledOutBy: SuggestionRule | null;
}

export interface ChatMessage {
  id: string;
  question: string;
  outcome: ChatOutcome;
  /** The reply as the AI worded it; null for steps of a suggestion, failed checks and older messages. */
  answer: string | null;
  sources: SourceOut[];
  planSources: PlanSource[];
  /** Set for ASK_NEEDS, SUGGESTED and NO_PLAN_FITS. */
  advice: PlanAdvice | null;
  createdAt: IsoDateTime;
}

export interface ChatHistory {
  messages: ChatMessage[];
  questionMaxChars: number;
}

// ------------------------------------------------------------------ insurance plans

export interface PlanHighlight {
  label: string;
  value: string;
}

export interface PlanExamplePrice {
  amount: number;
  cover: number;
  age: number;
  label: string;
  appliesTo: string;
  /** null: the document does not say. */
  gstIncluded: boolean | null;
}

export interface PlanSummary {
  id: string;
  insurer: string;
  name: string;
  /** Cover amounts in rupees, ascending; empty when the document does not state them plainly. */
  covers: number[];
  families: string[];
  waiting: PlanHighlight | null;
  highlights: PlanHighlight[];
  price: PlanExamplePrice | null;
  checkedAt: string;
  outdated: boolean;
}

export interface PlanFamilyOption {
  code: string;
  label: string;
}

export interface PlanList {
  plans: PlanSummary[];
  coverOptions: number[];
  familyOptions: PlanFamilyOption[];
}

export interface PlanFact {
  value: string;
  quote: string;
  document: string;
  page: number;
}

export interface PlanDetail {
  label: string;
  facts: PlanFact[];
}

export interface PlanDetailGroup {
  title: string;
  details: PlanDetail[];
}

export interface PlanDocument {
  key: string;
  title: string;
  url: string;
}

export interface PlanPriceRow {
  ageFrom: number;
  ageTo: number | null;
  amounts: (number | null)[];
}

export interface PlanPriceTable {
  label: string;
  appliesTo: string;
  /** null: the document does not say. */
  gstIncluded: boolean | null;
  document: string;
  page: number;
  covers: number[];
  rows: PlanPriceRow[];
}

export interface PlanPage {
  plan: PlanSummary;
  uins: string[];
  documents: PlanDocument[];
  groups: PlanDetailGroup[];
  priceTables: PlanPriceTable[];
}
