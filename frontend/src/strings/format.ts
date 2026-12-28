/** Formatting of dates, amounts, sources and finding details for display. */
import {
  type CaseResult,
  DocumentType,
  type DetailValue,
  Likelihood,
  type PlanSource,
  SourceKind,
  type SourceOut,
} from '../types/api';
import { strings } from './index';

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Finding detail keys whose values are rupee amounts (backend sends decimal strings). */
const MONEY_DETAIL_KEYS: ReadonlySet<string> = new Set([
  'sum_insured_remaining',
  'sub_limit',
  'charged_per_day',
  'limit_per_day',
]);

const moneyFormat = new Intl.NumberFormat(strings.locale.language, {
  style: 'currency',
  currency: strings.locale.currency,
  maximumFractionDigits: 2,
});
const dateFormat = new Intl.DateTimeFormat(strings.locale.language, { dateStyle: 'medium' });
const dateTimeFormat = new Intl.DateTimeFormat(strings.locale.language, {
  dateStyle: 'medium',
  timeStyle: 'short',
});

export function formatMoney(amount: string | number): string {
  const value = typeof amount === 'number' ? amount : Number(amount);
  return Number.isFinite(value) ? moneyFormat.format(value) : String(amount);
}

/** A YYYY-MM-DD date, shown without any time-zone shift. */
export function formatDate(isoDate: string): string {
  if (!ISO_DATE.test(isoDate)) return isoDate;
  const [year, month, day] = isoDate.split('-').map(Number) as [number, number, number];
  return dateFormat.format(new Date(year, month - 1, day));
}

export function formatDateTime(isoDateTime: string): string {
  const value = new Date(isoDateTime);
  return Number.isNaN(value.getTime()) ? isoDateTime : dateTimeFormat.format(value);
}

export function formatPageCount(pageCount: number | null): string {
  return pageCount === null ? strings.common.notAvailable : strings.common.pages(pageCount);
}

/** "Policy, page 12, section “Exclusions”" or "Hospital bill, page 2". */
/** "Care Supreme (Care Health Insurance): Prospectus, page 3". */
export function formatPlanSource(source: PlanSource): string {
  const document = strings.chat.planSource(source.plan, source.insurer, source.document);
  return source.page === null
    ? document
    : strings.plans.sourceIn(document, strings.common.page(source.page));
}

export function formatSource(source: SourceOut): string {
  const page = strings.common.page(source.page);
  const where =
    source.kind === SourceKind.Policy || source.documentType === DocumentType.Policy
      ? strings.finding.policySource(page)
      : strings.finding.documentSource(strings.labels.documentType[source.documentType], page);
  return source.section ? `${where}, ${strings.finding.section(source.section)}` : where;
}

/** Label for a finding detail key, or null when the key is not meant to be shown. */
export function detailLabel(key: string): string | null {
  return strings.detailLabels[key] ?? null;
}

export function formatDetailValue(key: string, value: DetailValue): string {
  if (value === null) return strings.common.notAvailable;
  if (MONEY_DETAIL_KEYS.has(key)) return formatMoney(String(value));
  const text = String(value);
  const known =
    strings.detailValueLabels[text] ??
    (strings.labels.ruleStatus as Readonly<Record<string, string>>)[text] ??
    (strings.labels.fieldName as Readonly<Record<string, string>>)[text] ??
    (strings.labels.consistencyStatus as Readonly<Record<string, string>>)[text];
  if (known !== undefined) return known;
  return ISO_DATE.test(text) ? formatDate(text) : text;
}

/** An extracted field value as written in the document; ISO dates are shown in local style. */
export function formatFieldValue(value: string): string {
  return ISO_DATE.test(value) ? formatDate(value) : value;
}

const RUPEES_PER_LAKH = 100_000;
const RUPEES_PER_CRORE = 10_000_000;
const wholeMoneyFormat = new Intl.NumberFormat(strings.locale.language, {
  style: 'currency',
  currency: strings.locale.currency,
  maximumFractionDigits: 0,
});

/** Whole rupees, e.g. a yearly price: "₹7,500". */
export function formatRupees(amount: number): string {
  return wholeMoneyFormat.format(amount);
}

/** A cover amount the way it is said in India: "₹50,000", "₹7.5 lakh", "₹1 crore". */
export function formatCover(amount: number): string {
  if (amount >= RUPEES_PER_CRORE) return strings.plans.crore(String(amount / RUPEES_PER_CRORE));
  if (amount >= RUPEES_PER_LAKH) return strings.plans.lakh(String(amount / RUPEES_PER_LAKH));
  return formatRupees(amount);
}

const LIKELIHOODS: ReadonlySet<string> = new Set(Object.values(Likelihood));

/** Label for a pre-claim likelihood band or a post-claim result. */
export function formatResult(result: CaseResult): string {
  return LIKELIHOODS.has(result)
    ? strings.labels.likelihood[result as Likelihood]
    : strings.labels.postClaimResult[result as Exclude<CaseResult, Likelihood>];
}
