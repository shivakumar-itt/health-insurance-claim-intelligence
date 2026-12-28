import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { api } from '../api/client';
import { routePaths } from '../app/routes';
import { strings } from '../strings';
import type { ChatMessage } from '../types/api';
import {
  CASE_ID,
  caseDetail,
  chatHistory,
  chatMessage,
  planList,
  planPage,
  planSummary,
} from './fixtures';
import { renderAt } from './renderRoute';

const text = strings.chat;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-8[0-9a-f]{3}-[0-9a-f]{12}$/;
const STORAGE_KEY = 'plan-chat-code';

const planAnswer = () =>
  chatMessage({
    question: 'What is the wait?',
    answer: 'The wait is 24 months.',
    sources: [],
    planSources: [
      {
        planId: 'example-care',
        plan: 'Example Care',
        insurer: 'Example Insurer',
        document: 'Information sheet',
        url: 'https://insurer.example/a.pdf',
        page: 3,
      },
    ],
  });

const button = (name: string) => screen.findByRole('button', { name });
const chat = () => screen.findByRole('dialog', { name: text.title });

async function send(question: string) {
  await userEvent.type(await screen.findByLabelText(text.question), `${question}{Enter}`);
}

describe('Asking about plans', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it.each(['/', routePaths.preClaim, routePaths.postClaim, '/unknown-page'])(
    'has one chat on every page: %s',
    async (path) => {
      renderAt(path);
      expect(await screen.findAllByRole('button', { name: text.askPlans })).toHaveLength(1);
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(api.getPlanChat).not.toHaveBeenCalled(); // nothing is loaded before it is opened
    },
  );

  it('opens and closes with the keyboard and keeps the draft', async () => {
    renderAt('/');
    await userEvent.click(await button(text.askPlans));
    expect(await chat()).toHaveFocus();
    await userEvent.type(await screen.findByLabelText(text.question), 'Half a que{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(await button(text.askPlans)).toHaveFocus();
    await userEvent.click(await button(text.askPlans));
    expect(screen.getByLabelText(text.question)).toHaveValue('Half a que');
  });

  it('asks about the plan of the card, until the visitor asks about all plans', async () => {
    vi.spyOn(api, 'listPlans').mockResolvedValue(planList(planSummary()));
    const ask = vi.spyOn(api, 'askAboutPlans').mockResolvedValue(planAnswer());
    renderAt('/');
    await userEvent.click(await button(strings.plans.askAbout('Example Care')));
    expect(within(await chat()).getByText('Example Care')).toBeInTheDocument();
    await send('What is the wait?');
    expect(ask).toHaveBeenLastCalledWith(
      expect.stringMatching(UUID),
      'What is the wait?',
      'example-care',
    );
    await screen.findByText('The wait is 24 months.');
    await userEvent.click(await button(text.allPlans));
    await send('And the others?');
    expect(ask).toHaveBeenLastCalledWith(expect.anything(), 'And the others?', null);
  });

  it('asks about the plan of the page and links each source to its page', async () => {
    vi.spyOn(api, 'getPlan').mockResolvedValue(planPage());
    const ask = vi.spyOn(api, 'askAboutPlans').mockResolvedValue(planAnswer());
    renderAt('/plans/example-care');
    await userEvent.click(await button(text.askPlan));
    expect(screen.queryByRole('button', { name: text.allPlans })).not.toBeInTheDocument();
    await send('What is the wait?');
    expect(ask).toHaveBeenCalledWith(expect.anything(), 'What is the wait?', 'example-care');
    const log = await screen.findByRole('log');
    const link = await within(log).findByRole('link', {
      name: /Example Care \(Example Insurer\): Information sheet, page 3/,
    });
    expect(link).toHaveAttribute('href', 'https://insurer.example/a.pdf#page=3');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('continues the conversation of this browser', async () => {
    const saved = '11111111-1111-4111-8111-111111111111';
    localStorage.setItem(STORAGE_KEY, saved);
    vi.spyOn(api, 'getPlanChat').mockResolvedValue(chatHistory(planAnswer()));
    renderAt('/');
    await userEvent.click(await button(text.askPlans));
    expect(await screen.findByText('The wait is 24 months.')).toBeInTheDocument();
    expect(api.getPlanChat).toHaveBeenCalledWith(saved);
  });

  it('works without browser storage', async () => {
    const blocked = () => {
      throw new Error('blocked');
    };
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked);
    renderAt('/');
    await userEvent.click(await button(text.askPlans));
    expect(await screen.findByText(text.plans.empty)).toBeInTheDocument();
    expect(api.getPlanChat).toHaveBeenCalledWith(expect.stringMatching(UUID));
  });

  it('clears the conversation only after confirmation and starts a new one', async () => {
    const load = vi
      .spyOn(api, 'getPlanChat')
      .mockResolvedValueOnce(chatHistory(planAnswer()))
      .mockResolvedValue(chatHistory());
    const clear = vi.spyOn(api, 'clearPlanChat').mockResolvedValue(undefined);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true);
    renderAt('/');
    await userEvent.click(await button(text.askPlans));
    await userEvent.click(await button(text.clear));
    expect(clear).not.toHaveBeenCalled();
    await userEvent.click(await button(text.clear));
    expect(confirm).toHaveBeenCalledWith(text.confirmClear);
    expect(await screen.findByText(text.plans.empty)).toBeInTheDocument();
    const [first, second] = load.mock.calls.map(([code]) => code);
    expect(clear).toHaveBeenCalledExactlyOnceWith(first);
    expect(second).not.toBe(first);
    expect(localStorage.getItem(STORAGE_KEY)).toBe(second);
  });

  it('cannot be cleared while an answer is on its way, and says if clearing failed', async () => {
    let answer: (message: ChatMessage) => void = () => undefined;
    vi.spyOn(api, 'getPlanChat').mockResolvedValue(chatHistory(planAnswer()));
    vi.spyOn(api, 'askAboutPlans').mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );
    vi.spyOn(api, 'clearPlanChat').mockRejectedValue(new Error('down'));
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderAt('/');
    await userEvent.click(await button(text.askPlans));
    await send('More?');
    expect(await button(text.clear)).toBeDisabled();
    answer(chatMessage({ id: 'b', question: 'More?', answer: 'Yes.' }));
    await screen.findByText('Yes.');
    await userEvent.click(await button(text.clear));
    expect(await within(await chat()).findByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Yes.')).toBeInTheDocument();
  });

  it('keeps the conversation about a claim apart and offers no clearing there', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(caseDetail());
    vi.spyOn(api, 'getChat').mockResolvedValue(chatHistory(chatMessage()));
    renderAt(`/cases/${CASE_ID}`);
    await userEvent.click(await button(text.askClaim));
    await screen.findByText('The waiting period is not complete.');
    expect(screen.queryByRole('button', { name: text.clear })).not.toBeInTheDocument();
    expect(api.getPlanChat).not.toHaveBeenCalled();
  });
});
