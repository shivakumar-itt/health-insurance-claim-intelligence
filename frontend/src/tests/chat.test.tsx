import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { api, ApiError } from '../api/client';
import { strings } from '../strings';
import { type ChatMessage, ChatOutcome, ErrorCode } from '../types/api';
import { CASE_ID, caseDetail, chatHistory, chatMessage, postClaimReport } from './fixtures';
import { renderAt } from './renderRoute';

const path = `/cases/${CASE_ID}`;

const panel = () => screen.findByRole('dialog', { name: strings.chat.title });
const openButton = () => screen.findByRole('button', { name: strings.chat.askClaim });

async function openClaimChat() {
  renderAt(path);
  await userEvent.click(await openButton());
}
const questionBox = () => screen.findByLabelText(strings.chat.question);

describe('Asking about a result', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getCase').mockResolvedValue(caseDetail());
  });

  it('shows the saved conversation with the sources of each answer', async () => {
    vi.spyOn(api, 'getChat').mockResolvedValue(
      chatHistory(
        chatMessage(),
        chatMessage({ id: 'b', question: 'And the total?', answer: 'It is ₹87,500.', sources: [] }),
      ),
    );
    await openClaimChat();
    const log = await screen.findByRole('log');
    expect(api.getChat).toHaveBeenCalledWith(CASE_ID);
    expect(within(log).getByText('The waiting period is not complete.')).toBeInTheDocument();
    expect(within(log).getByText('Policy, page 12, section “Waiting periods”')).toBeInTheDocument();
    expect(within(log).getByText(new RegExp(strings.chat.claim.ownSource))).toBeInTheDocument();
  });

  it('shows the question while waiting, then the answer, and clears the box', async () => {
    let answer: (message: ChatMessage) => void = () => undefined;
    const ask = vi.spyOn(api, 'askQuestion').mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );
    await openClaimChat();
    const box = await questionBox();
    const send = screen.getByRole('button', { name: strings.chat.send });
    expect(send).toBeDisabled();
    await userEvent.type(box, ' Why this result? {Enter}');

    expect(ask).toHaveBeenCalledExactlyOnceWith(CASE_ID, 'Why this result?');
    const log = screen.getByRole('log');
    expect(within(log).getByText('Why this result?')).toBeInTheDocument();
    expect(within(log).getByText(strings.chat.claim.answering)).toBeInTheDocument();
    expect(box).toHaveValue('');
    await userEvent.type(box, 'Second question{Enter}'); // one question at a time
    expect(ask).toHaveBeenCalledTimes(1);

    answer(chatMessage({ question: 'Why this result?' }));
    expect(await within(log).findByText('The waiting period is not complete.')).toBeInTheDocument();
    expect(within(log).queryByText(strings.chat.claim.answering)).not.toBeInTheDocument();
    expect(box).toHaveValue('Second question');
  });

  it('starts a new line with Shift+Enter and limits the length', async () => {
    const ask = vi.spyOn(api, 'askQuestion');
    await openClaimChat();
    const box = await questionBox();
    await userEvent.type(box, 'One{Shift>}{Enter}{/Shift}two');
    expect(box).toHaveValue('One\ntwo');
    expect(box).toHaveAttribute('maxlength', '100');
    expect(ask).not.toHaveBeenCalled();
  });

  it('asks an example question for the stage of the case', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({ stage: 'POST_CLAIM', report: postClaimReport() }),
    );
    const ask = vi.spyOn(api, 'askQuestion').mockResolvedValue(chatMessage());
    await openClaimChat();
    const [example] = strings.chat.examples.POST_CLAIM;
    await userEvent.click(await within(await panel()).findByRole('button', { name: example }));
    expect(ask).toHaveBeenCalledWith(CASE_ID, example);
    expect(await screen.findByText('The waiting period is not complete.')).toBeInTheDocument();
  });

  it('keeps the question when sending fails', async () => {
    vi.spyOn(api, 'askQuestion').mockRejectedValue(
      new ApiError(503, ErrorCode.InvalidModelOutput, 'bad'),
    );
    await openClaimChat();
    const box = await questionBox();
    await userEvent.type(box, 'Why?{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      strings.errors.byCode.INVALID_MODEL_OUTPUT,
    );
    expect(box).toHaveValue('Why?');
    expect(screen.queryByRole('log')).not.toBeInTheDocument();
  });

  it('shows a list of plans as written, without a source line', async () => {
    const answer = 'We have 2 plans on this website.\n\u2022 Example Insurer: Example Care';
    vi.spyOn(api, 'getChat').mockResolvedValue(
      chatHistory(chatMessage({ outcome: ChatOutcome.PlanList, answer, sources: [] })),
    );
    await openClaimChat();
    const log = await screen.findByRole('log');
    expect(within(log).getByText(/Example Insurer: Example Care/)).toBeInTheDocument();
    expect(within(log).queryByText(new RegExp(strings.finding.sources))).not.toBeInTheDocument();
  });

  it('says that a general explanation is not from a document', async () => {
    const explained = { outcome: ChatOutcome.Explained, answer: 'It is your share.', sources: [] };
    const refused = { id: 'b', outcome: ChatOutcome.Unsafe, answer: 'I cannot help.', sources: [] };
    vi.spyOn(api, 'getChat').mockResolvedValue(
      chatHistory(chatMessage(explained), chatMessage(refused)),
    );
    await openClaimChat();
    expect(await screen.findByText('It is your share.')).toBeInTheDocument();
    expect(screen.getByText('I cannot help.')).toBeInTheDocument();
    expect(screen.getAllByText(strings.chat.generalNote)).toHaveLength(1);
  });

  it('can reload a conversation that did not load', async () => {
    vi.spyOn(api, 'getChat')
      .mockRejectedValueOnce(new ApiError(503, ErrorCode.ExternalServiceUnavailable, 'down'))
      .mockResolvedValueOnce(chatHistory());
    await openClaimChat();
    const region = await panel();
    await userEvent.click(
      await within(region).findByRole('button', { name: strings.common.retry }),
    );
    expect(await within(region).findByText(strings.chat.claim.empty)).toBeInTheDocument();
  });

  it('shows the reply of the assistant to a message that needs no source', async () => {
    const answer = 'Hello! Ask me about this result.';
    vi.spyOn(api, 'getChat').mockResolvedValue(
      chatHistory(chatMessage({ outcome: ChatOutcome.SmallTalk, answer, sources: [] })),
    );
    await openClaimChat();
    const log = await screen.findByRole('log');
    expect(within(log).getByText(answer)).toBeInTheDocument();
    expect(within(log).queryByText(strings.chat.outcomes.SMALL_TALK)).not.toBeInTheDocument();
    expect(within(log).queryByText(new RegExp(strings.finding.sources))).not.toBeInTheDocument();
  });

  const unanswered = Object.keys(strings.chat.outcomes) as (keyof typeof strings.chat.outcomes)[];
  it.each(unanswered)('explains a question that was not answered: %s', async (outcome) => {
    vi.spyOn(api, 'getChat').mockResolvedValue(
      chatHistory(chatMessage({ outcome, answer: null, sources: [] })),
    );
    await openClaimChat();
    const log = await screen.findByRole('log');
    expect(within(log).getByText(strings.chat.outcomes[outcome])).toBeInTheDocument();
    expect(within(log).queryByText(new RegExp(strings.finding.sources))).not.toBeInTheDocument();
  });

  it('does not ask about a case without a result', async () => {
    vi.spyOn(api, 'getCase').mockResolvedValue(
      caseDetail({ status: 'FAILED', result: null, report: null }),
    );
    renderAt(path);
    expect(await screen.findByText(strings.cases.notAnalysed)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: strings.chat.askClaim })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: strings.chat.askPlans }));
    expect(await screen.findByText(strings.chat.plans.empty)).toBeInTheDocument();
    expect(api.getChat).not.toHaveBeenCalled();
  });
});
