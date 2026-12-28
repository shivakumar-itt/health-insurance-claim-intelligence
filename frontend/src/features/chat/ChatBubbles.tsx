import type { ReactNode } from 'react';

import { Icon } from '../../components/Icon';
import { strings } from '../../strings';
import { formatPlanSource, formatSource } from '../../strings/format';
import { type ChatMessage, ChatOutcome } from '../../types/api';
import { PlanSourceItem } from './PlanSourceItem';
import { PlanSuggestions } from './PlanSuggestions';

/** Up to this many sources are open at once; a longer list starts closed. */
const OPEN_SOURCES_MAX = 2;

export function ChatQuestion({ text }: { text: string }) {
  return (
    <div className="chat__bubble chat__bubble--user">
      <span className="visually-hidden">{strings.chat.you}</span>
      <p className="chat__text">{text}</p>
    </div>
  );
}

interface ChatAnswerProps {
  message: ChatMessage;
  /** Named as the source of an answer that cites no document. */
  ownSource: string;
}

function AssistantBubble({ children }: { children: ReactNode }) {
  return (
    <div className="chat__reply">
      <span className="chat__avatar">
        <Icon name="shield" />
      </span>
      <div className="chat__bubble chat__bubble--assistant">
        <span className="visually-hidden">{strings.chat.assistant}</span>
        {children}
      </div>
    </div>
  );
}

function Sources({ message, ownSource }: ChatAnswerProps) {
  const { sources, planSources } = message;
  const count = sources.length + planSources.length;
  if (count === 0) {
    return (
      <p className="chat__sources">
        {strings.finding.sources}: {ownSource}
      </p>
    );
  }
  return (
    <details className="chat__sources" open={count <= OPEN_SOURCES_MAX}>
      <summary>{strings.chat.sourcesCount(count)}</summary>
      <ul className="source-list">
        {sources.map((source, index) => (
          <li key={index}>{formatSource(source)}</li>
        ))}
        {planSources.map((source, index) => (
          <li key={`plan-${String(index)}`}>
            <PlanSourceItem source={source}>{formatPlanSource(source)}</PlanSourceItem>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Shown only where the assistant wrote no text. */
const fixedTexts: Readonly<Partial<Record<ChatOutcome, string>>> = strings.chat.outcomes;

function replyText({ outcome, answer, advice }: ChatMessage): string | null {
  return answer ?? advice?.question ?? fixedTexts[outcome] ?? null;
}

/**
 * A reply with its sources, a question for the visitor, or suggested plans. A fixed text appears
 * only where the assistant wrote none.
 */
export function ChatAnswer({ message, ownSource }: ChatAnswerProps) {
  const { advice, outcome } = message;
  const answered = outcome === ChatOutcome.Answered;
  return (
    <AssistantBubble>
      <p className="chat__text">{replyText(message)}</p>
      {advice !== null && advice.question === null && <PlanSuggestions advice={advice} />}
      {(answered || message.planSources.length > 0) && (
        <Sources message={message} ownSource={ownSource} />
      )}
      {outcome === ChatOutcome.Explained && (
        <p className="chat__sources">{strings.chat.generalNote}</p>
      )}
    </AssistantBubble>
  );
}

export function ChatTyping({ text }: { text: string }) {
  return (
    <AssistantBubble>
      <div className="chat__typing" role="status">
        <span className="chat__dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        {text}
      </div>
    </AssistantBubble>
  );
}
