import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { api } from '../api/client';
import { strings } from '../strings';
import type { ChatMessage, PlanAdvice, SuggestedPlan } from '../types/api';
import { chatHistory, chatMessage, planAdvice, planPage, planSource } from './fixtures';
import { renderAt } from './renderRoute';

const text = strings.chat.suggestions;
const QUESTION = 'Who is it for?';

function reply(outcome: ChatMessage['outcome'], advice: PlanAdvice | null, id = 'a') {
  return chatMessage({
    id,
    question: 'Which plan?',
    outcome,
    answer: null,
    sources: [],
    advice,
  });
}

const asks = (id?: string) => reply('ASK_NEEDS', planAdvice({ question: QUESTION }), id);

function suggested(overrides: Partial<SuggestedPlan> = {}): SuggestedPlan {
  return {
    planId: 'example-care',
    plan: 'Example Care',
    insurer: 'Example Insurer',
    cover: 1_000_000,
    prices: [],
    checks: [],
    ...overrides,
  };
}

async function openWith(...messages: ChatMessage[]) {
  vi.spyOn(api, 'getPlanChat').mockResolvedValue(chatHistory(...messages));
  renderAt('/');
  await userEvent.click(await screen.findByRole('button', { name: strings.chat.askPlans }));
  return screen.findByRole('log');
}

describe('Plan suggestions in the chat', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('asks the question from the backend, which can be skipped', async () => {
    const ask = vi.spyOn(api, 'askAboutPlans').mockResolvedValue(reply('PLAN_CHOICE', null, 'b'));
    const log = await openWith(asks());
    expect(within(log).getByText(QUESTION)).toBeInTheDocument();
    await userEvent.click(within(log).getByRole('button', { name: strings.chat.skip }));
    expect(ask).toHaveBeenCalledWith(expect.anything(), strings.chat.skip, null);
    expect(await within(log).findByText(strings.chat.outcomes.PLAN_CHOICE)).toBeInTheDocument();
    expect(within(log).queryByRole('button', { name: strings.chat.skip })).not.toBeInTheDocument();
  });

  it('offers to skip only the newest question, and not while an answer is on its way', async () => {
    vi.spyOn(api, 'askAboutPlans').mockReturnValue(new Promise(() => undefined));
    const log = await openWith(asks('a'), asks('b'));
    const skip = within(log).getByRole('button', { name: strings.chat.skip });
    await userEvent.click(skip);
    expect(skip).not.toBeInTheDocument();
  });

  it('shows what was told, the price, and why a plan fits, with sources', async () => {
    const log = await openWith(
      reply(
        'SUGGESTED',
        planAdvice({
          people: [
            { kind: 'ADULT', age: 34 },
            { kind: 'CHILD', age: null },
          ],
          cover: 1_000_000,
          budget: 20_000,
          illness: true,
          fitting: 4,
          plans: [
            suggested({
              prices: [
                { area: 'Zone 1', amount: 18_500, gstIncluded: false, source: planSource(9) },
              ],
              checks: [
                {
                  rule: 'AGES',
                  result: 'FITS',
                  label: null,
                  words: '18 to 65 years',
                  source: planSource(3),
                },
                { rule: 'BUDGET', result: 'WATCH', label: 'Zone 1', words: null, source: null },
                {
                  rule: 'PREFERENCE',
                  result: 'NOT_CHECKED',
                  label: 'Maternity cover',
                  words: null,
                  source: null,
                },
              ],
            }),
          ],
        }),
      ),
    );
    for (const told of [
      'For: adult aged 34, child (age not told)',
      'Cover: ₹10 lakh',
      'Budget: ₹20,000 a year',
      text.needs.illness,
      '₹18,500',
      'Maternity cover',
      text.budgetOnlyIn('Zone 1'),
      text.shown(1, 4),
      text.reminder,
    ]) {
      expect(within(log).getByText(told)).toBeInTheDocument();
    }
    expect(within(log).getByText(/Zone 1\. GST not included\./)).toBeInTheDocument();
    expect(within(log).getByText(/“18 to 65 years”/)).toBeInTheDocument();
    expect(within(log).getByRole('link', { name: /Prospectus, page 3/ })).toHaveAttribute(
      'href',
      'https://insurer.example/a.pdf#page=3',
    );
    expect(within(log).queryByText(strings.finding.sources, { exact: false })).toBeNull();
  });

  it('says when a price is missing or over the budget, and shows equal lines once', async () => {
    const ages = {
      rule: 'AGES',
      result: 'NOT_CHECKED',
      label: null,
      words: null,
      source: null,
    } as const;
    const log = await openWith(
      reply(
        'SUGGESTED',
        planAdvice({
          fitting: 1,
          plans: [
            suggested({
              cover: null,
              checks: [ages, ages, { ...ages, rule: 'BUDGET', result: 'WATCH' }],
            }),
          ],
        }),
      ),
    );
    expect(within(log).getByText(text.noPrice)).toBeInTheDocument();
    expect(within(log).getByText(text.overBudget)).toBeInTheDocument();
    expect(within(log).getAllByText(text.rules.AGES)).toHaveLength(1);
    expect(within(log).queryByText(/Showing/)).not.toBeInTheDocument();
  });

  it('opens the page of a plan and closes the chat so the page can be seen', async () => {
    vi.spyOn(api, 'getPlan').mockResolvedValue(planPage());
    const log = await openWith(
      reply('SUGGESTED', planAdvice({ fitting: 1, plans: [suggested()] })),
    );
    await userEvent.click(within(log).getByRole('link', { name: 'Example Care' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Example Care' })).toBeInTheDocument();
  });

  it.each([
    ['COVER', text.ruledOutBy.COVER],
    [null, undefined],
  ] as const)('explains when no plan fits: %s', async (ruledOutBy, reason) => {
    const log = await openWith(reply('NO_PLAN_FITS', planAdvice({ cover: 9e7, ruledOutBy })));
    expect(within(log).getByText(strings.chat.outcomes.NO_PLAN_FITS)).toBeInTheDocument();
    expect(within(log).getByText(text.change)).toBeInTheDocument();
    expect(within(log).queryByText(/Most were left out/)?.textContent).toBe(reason);
    expect(within(log).queryByText(text.reminder)).not.toBeInTheDocument();
  });
});
