import { type KeyboardEvent, type ReactNode, type SubmitEvent } from 'react';

import { Button } from '../../components/Button';
import { Icon } from '../../components/Icon';
import { strings } from '../../strings';

const QUESTION_ID = 'chat-question';

interface ChatComposerProps {
  draft: string;
  maxChars: number;
  waiting: boolean;
  onChange: (draft: string) => void;
  onSend: () => void;
  /** The note below the box. */
  children: ReactNode;
}

/** Where the visitor writes a question. */
export function ChatComposer(props: ChatComposerProps) {
  const { draft, maxChars, waiting, onChange, onSend, children } = props;

  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSend();
  };

  /** Enter sends and Shift+Enter starts a new line; Enter that confirms IME text does neither. */
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    onSend();
  };

  return (
    <form className="chat__composer" onSubmit={onSubmit}>
      <label htmlFor={QUESTION_ID} className="visually-hidden">
        {strings.chat.question}
      </label>
      <div className="chat__input">
        <textarea
          id={QUESTION_ID}
          rows={1}
          placeholder={strings.chat.placeholder}
          maxLength={maxChars}
          value={draft}
          onChange={(event) => {
            onChange(event.target.value);
          }}
          onKeyDown={onKeyDown}
        />
        <Button
          type="submit"
          className="chat__send"
          aria-label={strings.chat.send}
          disabled={waiting || draft.trim() === ''}
        >
          <Icon name="send" />
        </Button>
      </div>
      <p className="chat__note">{children}</p>
    </form>
  );
}
