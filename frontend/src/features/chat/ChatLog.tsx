import { useEffect, useRef } from 'react';

import { EmptyState } from '../../components/EmptyState';
import { strings } from '../../strings';
import { type ChatMessage, ChatOutcome } from '../../types/api';
import { ChatAnswer, ChatQuestion, ChatTyping } from './ChatBubbles';

interface ChatWelcomeProps {
  text: string;
  examples: readonly string[];
  onAsk: (question: string) => void;
}

/** Shown before the first question. */
export function ChatWelcome({ text, examples, onAsk }: ChatWelcomeProps) {
  return (
    <div className="chat__welcome">
      <EmptyState>{text}</EmptyState>
      <div className="chat__examples">
        {examples.map((example) => (
          <button
            key={example}
            type="button"
            className="chat__example"
            onClick={() => {
              onAsk(example);
            }}
          >
            {example}
          </button>
        ))}
      </div>
    </div>
  );
}

interface ChatLogProps {
  messages: ChatMessage[];
  /** The question that is waiting for its answer. */
  pending: string | null;
  answeringText: string;
  /** Named as the source of an answer that cites no document. */
  ownSource: string;
  onAsk: (question: string) => void;
}

/** The questions and answers so far. */
export function ChatLog({ messages, pending, answeringText, ownSource, onAsk }: ChatLogProps) {
  const log = useRef<HTMLDivElement>(null);
  const canSkip = pending === null && messages.at(-1)?.outcome === ChatOutcome.AskNeeds;

  // Show the newest exchange from its start: an answer can be longer than the window.
  useEffect(() => {
    const newest = [...(log.current?.querySelectorAll<HTMLElement>('.chat__turn') ?? [])].at(-1);
    if (log.current && newest) log.current.scrollTop = newest.offsetTop - log.current.offsetTop;
  }, [messages, pending]);

  return (
    <div ref={log} className="chat__log" role="log" aria-label={strings.chat.logLabel} tabIndex={0}>
      {messages.map((message) => (
        <div key={message.id} className="chat__turn">
          <ChatQuestion text={message.question} />
          <ChatAnswer message={message} ownSource={ownSource} />
        </div>
      ))}
      {canSkip && (
        <button
          type="button"
          className="chat__example chat__skip"
          onClick={() => {
            onAsk(strings.chat.skip);
          }}
        >
          {strings.chat.skip}
        </button>
      )}
      {pending !== null && (
        <div className="chat__turn">
          <ChatQuestion text={pending} />
          <ChatTyping text={answeringText} />
        </div>
      )}
    </div>
  );
}
