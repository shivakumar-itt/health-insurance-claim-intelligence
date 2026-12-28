import { describe, expect, it } from 'vitest';

import { strings } from '../strings';
import {
  detailLabel,
  formatDate,
  formatDetailValue,
  formatMoney,
  formatResult,
  formatSource,
} from '../strings/format';

describe('format', () => {
  it('formats a policy source with page and section', () => {
    expect(
      formatSource({ kind: 'POLICY', documentType: 'POLICY', page: 12, section: 'Exclusions' }),
    ).toBe('Policy, page 12, section “Exclusions”');
  });

  it('formats a claim document source with its type and page', () => {
    expect(formatSource({ kind: 'DOCUMENT', documentType: 'HOSPITAL_BILL', page: 2 })).toBe(
      'Hospital bill, page 2',
    );
  });

  it('formats dates without a time-zone shift', () => {
    expect(formatDate('2026-01-05')).toContain('2026');
    expect(formatDate('2026-01-05')).toContain('5');
    expect(formatDate('not a date')).toBe('not a date');
  });

  it('formats rupee amounts in Indian style', () => {
    expect(formatMoney('125000.00')).toMatch(/1,25,000/);
    expect(formatMoney('abc')).toBe('abc');
  });

  it('labels detail keys and hides unknown keys', () => {
    expect(detailLabel('completed_months')).toBe(strings.detailLabels['completed_months']);
    expect(detailLabel('internal_key')).toBeNull();
  });

  it('formats detail values: units, statuses, money and dates', () => {
    expect(formatDetailValue('required_unit', 'MONTHS')).toBe('months');
    expect(formatDetailValue('rule_status', 'APPLIES_NOT_VERIFIED')).toBe(
      strings.labels.ruleStatus.APPLIES_NOT_VERIFIED,
    );
    expect(formatDetailValue('limit_per_day', '5000.00')).toMatch(/5,000/);
    expect(formatDetailValue('treatment_date', '2026-12-20')).toContain('2026');
    expect(formatDetailValue('accident', true)).toBe(strings.common.yes);
    expect(formatDetailValue('cap', null)).toBe(strings.common.notAvailable);
  });

  it('labels both pre-claim and post-claim results', () => {
    expect(formatResult('LIKELY')).toBe(strings.labels.likelihood.LIKELY);
    expect(formatResult('GROUNDS_TO_CHALLENGE')).toBe(
      strings.labels.postClaimResult.GROUNDS_TO_CHALLENGE,
    );
  });
});
