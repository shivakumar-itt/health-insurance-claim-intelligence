/** The random code of this browser's conversation about plans. Whoever knows it can read it. */
const STORAGE_KEY = 'plan-chat-code';
const CODE_PATTERN = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

const CODE_TEMPLATE = 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'; // UUID version 4
const HEX_DIGITS = '0123456789abcdef';

/** `crypto.randomUUID` is missing on plain-http addresses; `getRandomValues` never is. */
function randomCode(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(CODE_TEMPLATE.length));
  return CODE_TEMPLATE.replace(/x/g, (_, position: number) =>
    HEX_DIGITS.charAt((bytes[position] ?? 0) % HEX_DIGITS.length),
  );
}

/** Start a new conversation. Without browser storage it lasts until the page is reloaded. */
export function newConversationCode(): string {
  const code = randomCode();
  try {
    localStorage.setItem(STORAGE_KEY, code);
  } catch {
    // Storage is blocked or full: the code is kept in memory only.
  }
  return code;
}

export function savedConversationCode(): string {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved !== null && CODE_PATTERN.test(saved)) return saved;
  } catch {
    // Storage is blocked: start a new conversation.
  }
  return newConversationCode();
}
