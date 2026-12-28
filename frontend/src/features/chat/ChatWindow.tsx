import { type KeyboardEvent, useEffect, useRef, useState } from 'react';

import { api } from '../../api/client';
import { Button } from '../../components/Button';
import { Icon } from '../../components/Icon';
import { strings } from '../../strings';
import type { ChatPage, ChatPlan } from './chatContext';
import { type ChatSource, Conversation } from './Conversation';
import { newConversationCode, savedConversationCode } from './conversationCode';
import './chat.css';

interface ChatWindowProps {
  page: ChatPage;
  askedPlan: ChatPlan | null;
  onForgetPlan: () => void;
  isOpen: boolean;
  onOpen: () => void;
  onClose: () => void;
}

function buttonLabel(page: ChatPage): string {
  if (page.claim) return strings.chat.askClaim;
  return page.plan ? strings.chat.askPlan : strings.chat.askPlans;
}

/**
 * On a claim's page it shows the conversation saved with that claim; everywhere else, this
 * browser's conversation about plans. Closing only hides it, so a waiting answer is not lost.
 */
export function ChatWindow(props: ChatWindowProps) {
  const { page, askedPlan, onForgetPlan, isOpen, onOpen, onClose } = props;
  const [wasOpened, setWasOpened] = useState(isOpen);
  const [code, setCode] = useState(savedConversationCode);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  if (isOpen && !wasOpened) setWasOpened(true);

  useEffect(() => {
    if (wasOpened) (isOpen ? panel : button).current?.focus();
  }, [isOpen, wasOpened]);

  const { claim } = page;
  const plan = claim ? null : (page.plan ?? askedPlan);
  const source: ChatSource = claim
    ? {
        load: () => api.getChat(claim.caseId),
        ask: (question) => api.askQuestion(claim.caseId, question),
        texts: strings.chat.claim,
        examples: strings.chat.examples[claim.stage],
      }
    : {
        load: () => api.getPlanChat(code),
        ask: (question) => api.askAboutPlans(code, question, plan?.id ?? null),
        clear: async () => {
          await api.clearPlanChat(code);
          setCode(newConversationCode());
        },
        texts: strings.chat.plans,
        examples: plan ? strings.chat.planExamples : strings.chat.plansExamples,
      };

  return (
    <>
      <button
        ref={button}
        type="button"
        className="button button--primary chat-open"
        hidden={isOpen}
        onClick={onOpen}
      >
        <Icon name="chat" />
        {buttonLabel(page)}
      </button>
      {wasOpened && (
        <section
          ref={panel}
          className="chat"
          role="dialog"
          aria-label={strings.chat.title}
          tabIndex={-1}
          hidden={!isOpen}
          onKeyDown={(event: KeyboardEvent) => {
            if (event.key === 'Escape') onClose();
          }}
        >
          <header className="chat__header">
            <span className="chat__avatar">
              <Icon name="chat" />
            </span>
            <div className="chat__heading">
              <h2>{strings.chat.title}</h2>
              <p>{source.texts.subtitle}</p>
            </div>
            <Button className="chat__close" aria-label={strings.chat.close} onClick={onClose}>
              <Icon name="cross" />
            </Button>
          </header>
          {plan && (
            <p className="chat__topic">
              <span>
                {strings.chat.about} <strong>{plan.name}</strong>
              </span>
              {!page.plan && (
                <button type="button" className="chat__link" onClick={onForgetPlan}>
                  {strings.chat.allPlans}
                </button>
              )}
            </p>
          )}
          <Conversation key={claim ? claim.caseId : code} source={source} />
        </section>
      )}
    </>
  );
}
