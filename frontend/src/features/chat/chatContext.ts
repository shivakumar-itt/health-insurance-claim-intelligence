import { createContext, useContext, useEffect } from 'react';

import type { CaseStage } from '../../types/api';

export interface ChatClaim {
  caseId: string;
  stage: CaseStage;
}

export interface ChatPlan {
  id: string;
  name: string;
}

/** What the page on screen shows; the chat answers about it. */
export interface ChatPage {
  claim?: ChatClaim;
  plan?: ChatPlan;
}

interface ChatControls {
  /** Open the chat window, optionally with a plan in mind. */
  open: (plan?: ChatPlan) => void;
  /** Hide the chat window; the conversation is kept. */
  close: () => void;
  setPage: (page: ChatPage) => void;
}

export const ChatContext = createContext<ChatControls | null>(null);

export function useChat(): ChatControls {
  const controls = useContext(ChatContext);
  if (controls === null) throw new Error('useChat must be used inside ChatProvider');
  return controls;
}

/** While the calling page is shown, the chat also answers about this claim. */
export function useChatAboutClaim(caseId: string, stage: CaseStage): void {
  const { setPage } = useChat();
  useEffect(() => {
    setPage({ claim: { caseId, stage } });
    return () => {
      setPage({});
    };
  }, [setPage, caseId, stage]);
}

/** While the calling page is shown, questions are about this plan unless they name another. */
export function useChatAboutPlan(id: string, name: string): void {
  const { setPage } = useChat();
  useEffect(() => {
    setPage({ plan: { id, name } });
    return () => {
      setPage({});
    };
  }, [setPage, id, name]);
}
