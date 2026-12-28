import { useState } from 'react';

import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useAsync, useSubmit } from '../../hooks/useAsync';
import { strings } from '../../strings';
import type { ChatHistory, ChatMessage } from '../../types/api';
import { ChatComposer } from './ChatComposer';
import { ChatLog, ChatWelcome } from './ChatLog';

/** One conversation: where it is stored, and the texts that go with it. */
export interface ChatSource {
  load: () => Promise<ChatHistory>;
  ask: (question: string) => Promise<ChatMessage>;
  /** Only for conversations the visitor can delete. */
  clear?: () => Promise<void>;
  texts: { subtitle: string; empty: string; answering: string; note: string; ownSource: string };
  examples: readonly string[];
}

interface LoadedProps {
  source: ChatSource;
  history: ChatHistory;
}

function LoadedConversation({ source, history }: LoadedProps) {
  const [messages, setMessages] = useState<ChatMessage[]>(history.messages);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<string | null>(null);
  const { state, submit } = useSubmit(source.ask);
  const { clear } = source;
  const clearing = useSubmit(clear ?? (() => Promise.resolve()));

  const ask = async (text: string) => {
    const question = text.trim();
    if (question === '' || pending !== null) return;
    setPending(question);
    setDraft('');
    const message = await submit(question);
    setPending(null);
    if (message === undefined) {
      setDraft(question); // failed: keep the question so it can be sent again
    } else {
      setMessages((current) => [...current, message]);
    }
  };

  const onAsk = (question: string) => void ask(question);

  return (
    <>
      {messages.length === 0 && pending === null ? (
        <ChatWelcome text={source.texts.empty} examples={source.examples} onAsk={onAsk} />
      ) : (
        <ChatLog
          messages={messages}
          pending={pending}
          answeringText={source.texts.answering}
          ownSource={source.texts.ownSource}
          onAsk={onAsk}
        />
      )}
      {state.status === 'error' && <ErrorMessage error={state.error} />}
      {clearing.state.status === 'error' && <ErrorMessage error={clearing.state.error} />}
      <ChatComposer
        draft={draft}
        maxChars={history.questionMaxChars}
        waiting={pending !== null}
        onChange={setDraft}
        onSend={() => {
          onAsk(draft);
        }}
      >
        {source.texts.note}{' '}
        {clear !== undefined && messages.length > 0 && (
          <button
            type="button"
            className="chat__link"
            disabled={pending !== null || clearing.state.status === 'submitting'}
            onClick={() => {
              if (window.confirm(strings.chat.confirmClear)) void clearing.submit();
            }}
          >
            {strings.chat.clear}
          </button>
        )}
      </ChatComposer>
    </>
  );
}

/** Loads a conversation and lets the visitor continue it. */
export function Conversation({ source }: { source: ChatSource }) {
  const history = useAsync(source.load);
  return (
    <div className="chat__body">
      {history.status === 'loading' && <LoadingState />}
      {history.status === 'error' && (
        <ErrorMessage error={history.error} onRetry={history.reload} />
      )}
      {history.status === 'success' && (
        <LoadedConversation source={source} history={history.data} />
      )}
    </div>
  );
}
