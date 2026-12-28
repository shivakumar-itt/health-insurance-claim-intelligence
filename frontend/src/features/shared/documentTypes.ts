import { DocumentType } from '../../types/api';

/**
 * Types a claim paper can be given. The policy and the rejection letter have their own upload
 * slots in the flows (the API takes the policy separately and needs exactly one letter).
 */
export const CLAIM_PAPER_TYPES: readonly DocumentType[] = Object.values(DocumentType).filter(
  (type) => type !== DocumentType.Policy && type !== DocumentType.RejectionLetter,
);
