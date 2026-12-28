import { type ReactNode, useMemo, useState } from 'react';

import { ChatContext, type ChatPage, type ChatPlan } from './chatContext';
import { ChatWindow } from './ChatWindow';

/** The one chatbot of the application: its button and window are on every page. */
export function ChatProvider({ children }: { children: ReactNode }) {
  const [page, setPage] = useState<ChatPage>({});
  const [askedPlan, setAskedPlan] = useState<ChatPlan | null>(null);
  const [isOpen, setIsOpen] = useState(false);

  const controls = useMemo(
    () => ({
      open: (plan?: ChatPlan) => {
        if (plan !== undefined) setAskedPlan(plan);
        setIsOpen(true);
      },
      close: () => {
        setIsOpen(false);
      },
      setPage,
    }),
    [],
  );

  return (
    <ChatContext value={controls}>
      {children}
      <ChatWindow
        page={page}
        askedPlan={askedPlan}
        onForgetPlan={() => {
          setAskedPlan(null);
        }}
        isOpen={isOpen}
        onOpen={() => {
          setIsOpen(true);
        }}
        onClose={controls.close}
      />
    </ChatContext>
  );
}
