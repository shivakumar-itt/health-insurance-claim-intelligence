/** Turning form text into request values. Format checks only; the server validates again. */

const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/;
const WHOLE_NUMBER_PATTERN = /^\d+$/;

export type TriState = 'yes' | 'no' | 'unknown';

export function isValidAmount(text: string): boolean {
  return text.trim() === '' || AMOUNT_PATTERN.test(text.trim());
}

export function isValidWholeNumber(text: string): boolean {
  return text.trim() === '' || WHOLE_NUMBER_PATTERN.test(text.trim());
}

/** The trimmed text, or undefined when empty (so the key is left out of the request). */
export function optionalText(text: string): string | undefined {
  const value = text.trim();
  return value === '' ? undefined : value;
}

export function optionalWholeNumber(text: string): number | undefined {
  const value = text.trim();
  return value === '' ? undefined : Number(value);
}

export function triStateValue(value: TriState): boolean | null {
  if (value === 'unknown') return null;
  return value === 'yes';
}
