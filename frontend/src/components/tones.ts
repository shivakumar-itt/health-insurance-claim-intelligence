/** Colour tone for each status the UI shows (colours themselves live in app/theme.css). */
import type {
  CaseResult,
  CaseStatus,
  CheckOutcome,
  ConsistencyStatus,
  LetterAuditStatus,
} from '../types/api';

export type Tone = 'neutral' | 'success' | 'warning' | 'danger' | 'info';

export const resultTone = {
  LIKELY: 'success',
  UNCERTAIN: 'warning',
  UNLIKELY: 'danger',
  CANNOT_ESTIMATE: 'neutral',
  APPEARS_JUSTIFIED: 'neutral',
  GROUNDS_TO_CHALLENGE: 'success',
  CANNOT_ASSESS: 'neutral',
} as const satisfies Record<CaseResult, Tone>;

export const caseStatusTone = {
  CREATED: 'neutral',
  ANALYSED: 'success',
  FAILED: 'danger',
} as const satisfies Record<CaseStatus, Tone>;

export const outcomeTone = {
  SATISFIED: 'success',
  BLOCKING: 'danger',
  OPEN_CONDITION: 'warning',
  MISSING_INFORMATION: 'warning',
  NOT_ASSESSABLE: 'neutral',
  NOT_APPLICABLE: 'neutral',
} as const satisfies Record<CheckOutcome, Tone>;

export const consistencyTone = {
  CONSISTENT: 'success',
  LIKELY_SAME: 'info',
  MISMATCH: 'danger',
  CANNOT_VERIFY: 'neutral',
} as const satisfies Record<ConsistencyStatus, Tone>;

export const letterAuditTone = {
  SUPPORTED: 'neutral',
  CONTRADICTED: 'success',
  CANNOT_VERIFY: 'warning',
} as const satisfies Record<LetterAuditStatus, Tone>;
