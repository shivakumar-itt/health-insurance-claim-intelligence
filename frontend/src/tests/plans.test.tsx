import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { gstText } from '../features/plans/gstText';
import { strings } from '../strings';
import { formatCover } from '../strings/format';
import { ErrorCode } from '../types/api';
import { planList, planPage, planSummary } from './fixtures';
import { renderAt } from './renderRoute';

const text = strings.plans;

const unpriced = planSummary({
  id: 'other-plan',
  insurer: 'Other Insurer',
  name: 'Other Plan',
  covers: [],
  families: ['INDIVIDUAL'],
  waiting: null,
  highlights: [],
  price: null,
  outdated: true,
});

function names(): (string | null)[] {
  return screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent);
}

describe('What is said about GST', () => {
  it.each([
    [true, text.gstIncluded],
    [false, text.gstExcluded],
    [null, text.gstNotStated],
  ])('%s', (included, expected) => {
    expect(gstText(included)).toBe(expected);
  });
});

describe('Insurance plans on the home page', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listCases').mockResolvedValue([]);
  });

  it('shows what each document says, and says so when it does not', async () => {
    vi.spyOn(api, 'listPlans').mockResolvedValue(planList(planSummary(), unpriced));
    renderAt('/');
    const first = await screen.findByRole('listitem', { name: 'Example Care' });
    expect(within(first).getByText('₹5 lakh to ₹1 crore')).toBeInTheDocument();
    expect(within(first).getByText('₹7,500')).toBeInTheDocument();
    expect(within(first).getByText(/GST not included/)).toBeInTheDocument();
    expect(
      within(first).getByRole('link', { name: text.detailsOf('Example Care') }),
    ).toHaveAttribute('href', '/plans/example-care');
    const second = screen.getByRole('listitem', { name: 'Other Plan' });
    expect(within(second).getByText(text.noPrice)).toBeInTheDocument();
    expect(within(second).getByText(text.notStated)).toBeInTheDocument();
    expect(within(second).getByText(text.outdated)).toBeInTheDocument();
  });

  it('filters by text, insurer, cover, family and price, and can be cleared', async () => {
    vi.spyOn(api, 'listPlans').mockResolvedValue(planList(planSummary(), unpriced));
    renderAt('/');
    const user = userEvent.setup();
    const search = await screen.findByLabelText(text.search);
    expect(names()).toEqual(['Example Care', 'Other Plan']);

    await user.type(search, 'insurer OTHER');
    expect(names()).toEqual(['Other Plan']);
    await user.clear(search);

    await user.selectOptions(screen.getByLabelText(text.insurer), 'Example Insurer');
    expect(names()).toEqual(['Example Care']);
    await user.selectOptions(screen.getByLabelText(text.insurer), text.anyInsurer);

    await user.selectOptions(screen.getByLabelText(text.cover), formatCover(10_000_000));
    expect(names()).toEqual(['Example Care']);
    await user.selectOptions(screen.getByLabelText(text.cover), text.anyCover);

    await user.selectOptions(screen.getByLabelText(text.family), 'Family on one policy');
    expect(names()).toEqual(['Example Care']);
    await user.click(screen.getByLabelText(text.pricedOnly));
    await user.selectOptions(screen.getByLabelText(text.insurer), 'Other Insurer');
    expect(screen.getByText(text.noMatch)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: text.clear }));
    expect(names()).toEqual(['Example Care', 'Other Plan']);
  });

  it('says when no plans are published', async () => {
    renderAt('/');
    expect(await screen.findByText(text.empty)).toBeInTheDocument();
  });

  it('keeps the rest of the page when plans cannot be loaded', async () => {
    vi.spyOn(api, 'listPlans').mockRejectedValue(
      new ApiError(503, ErrorCode.ExternalServiceUnavailable, 'down'),
    );
    renderAt('/');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(await screen.findByText(strings.cases.empty)).toBeInTheDocument();
  });
});

describe('Plan page', () => {
  it('links every detail to its page in the document and lists missing ones', async () => {
    vi.spyOn(api, 'getPlan').mockResolvedValue(planPage());
    renderAt('/plans/example-care');
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Example Care');
    expect(screen.getByText(/EXAHLIP26001V012526/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Information sheet, page 3/ })).toHaveAttribute(
      'href',
      'https://insurer.example/a.pdf#page=3',
    );
    expect(screen.getByText(text.notStated)).toBeInTheDocument();
  });

  it('shows the insurer’s sentence unless the value already says it', async () => {
    const [group] = planPage().groups;
    const fact = (value: string, quote: string) => ({ value, quote, document: 'sheet', page: 3 });
    const facts = [
      fact('20% of each claim', 'At other hospitals you pay 20% of each claim.'),
      fact('Lifelong renewal', '• Lifelong renewal.'),
    ];
    const details = [{ label: 'Rules', facts }];
    vi.spyOn(api, 'getPlan').mockResolvedValue(
      planPage({ groups: [{ title: group?.title ?? '', details }] }),
    );
    renderAt('/plans/example-care');
    expect(
      await screen.findByText(text.quote('At other hospitals you pay 20% of each claim.')),
    ).toBeInTheDocument();
    expect(screen.queryByText(text.quote('• Lifelong renewal.'))).not.toBeInTheDocument();
  });

  it('shows the price table for an area and an age', async () => {
    vi.spyOn(api, 'getPlan').mockResolvedValue(planPage());
    renderAt('/plans/example-care');
    const user = userEvent.setup();
    const age = await screen.findByLabelText(new RegExp(text.priceAge));
    expect(screen.getAllByRole('row')).toHaveLength(3);
    await user.type(age, '60');
    const row = screen.getByRole('row', { name: /41 and above/ });
    expect(within(row).getByText('₹9,000')).toBeInTheDocument();
    expect(within(row).getByText(text.notOffered)).toBeInTheDocument();
    expect(screen.getAllByRole('row')).toHaveLength(2);
    await user.selectOptions(screen.getByLabelText(text.priceArea), 'Large cities');
    expect(screen.getByText('₹6,100')).toBeInTheDocument();
    expect(screen.getByText(/GST included/)).toBeInTheDocument();
    await user.clear(age);
    await user.type(age, 'abc');
    expect(screen.getByText(text.noAge)).toBeInTheDocument();
  });

  it('says when the insurer publishes no prices', async () => {
    vi.spyOn(api, 'getPlan').mockResolvedValue(
      planPage({ priceTables: [], plan: planSummary({ price: null }) }),
    );
    renderAt('/plans/example-care');
    expect(await screen.findAllByText(new RegExp(text.noPrice))).toHaveLength(2);
  });

  it('shows an error for an unknown plan', async () => {
    vi.spyOn(api, 'getPlan').mockRejectedValue(
      new ApiError(404, ErrorCode.NotFound, 'Plan not found'),
    );
    renderAt('/plans/unknown');
    expect(await screen.findByRole('alert')).toHaveTextContent(strings.errors.byCode.NOT_FOUND);
  });
});

describe('formatCover', () => {
  it('uses lakh and crore', () => {
    expect([50_000, 750_000, 10_000_000].map(formatCover)).toEqual([
      '₹50,000',
      '₹7.5 lakh',
      '₹1 crore',
    ]);
  });
});
