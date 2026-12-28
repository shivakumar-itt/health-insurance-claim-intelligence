/**
 * Every user-facing sentence in the frontend lives here. Components import from this
 * module instead of writing text inline, so wording can be reviewed and changed in one place.
 * Labels for backend codes are checked for completeness against the API types with `satisfies`.
 */
import type {
  CaseStage,
  CaseStatus,
  ChatOutcome,
  CheckOutcome,
  ConsistencyStatus,
  DocumentType,
  ErrorCode,
  FieldName,
  FindingType,
  LetterAuditStatus,
  Likelihood,
  PolicyTermName,
  PostClaimResult,
  ReasonCode,
  RejectionBasis,
  RuleId,
  RuleStatus,
  SuggestionRule,
} from '../types/api';

const documentTypeLabels = {
  POLICY: 'Policy',
  REJECTION_LETTER: 'Rejection letter',
  HOSPITAL_BILL: 'Hospital bill',
  DISCHARGE_SUMMARY: 'Discharge summary',
  ID_PROOF: 'ID proof',
  CLAIM_FORM: 'Claim form',
  OTHER: 'Other document',
} as const satisfies Record<DocumentType, string>;

const stageLabels = {
  PRE_CLAIM: 'Pre-claim',
  POST_CLAIM: 'Post-claim',
} as const satisfies Record<CaseStage, string>;

const caseStatusLabels = {
  CREATED: 'Not analysed yet',
  ANALYSED: 'Analysed',
  FAILED: 'Analysis failed',
} as const satisfies Record<CaseStatus, string>;

const likelihoodLabels = {
  LIKELY: 'Likely to be approved',
  UNCERTAIN: 'Uncertain',
  UNLIKELY: 'Unlikely to be approved',
  CANNOT_ESTIMATE: 'Cannot estimate',
} as const satisfies Record<Likelihood, string>;

const postClaimResultLabels = {
  APPEARS_JUSTIFIED: 'Rejection appears justified',
  GROUNDS_TO_CHALLENGE: 'Grounds to challenge',
  CANNOT_ASSESS: 'Cannot assess',
} as const satisfies Record<PostClaimResult, string>;

const consistencyStatusLabels = {
  CONSISTENT: 'Consistent',
  LIKELY_SAME: 'Please confirm',
  MISMATCH: 'Mismatch',
  CANNOT_VERIFY: 'Cannot verify',
} as const satisfies Record<ConsistencyStatus, string>;

const letterAuditStatusLabels = {
  SUPPORTED: 'Supported',
  CONTRADICTED: 'Contradicted',
  CANNOT_VERIFY: 'Cannot verify',
} as const satisfies Record<LetterAuditStatus, string>;

const checkOutcomeLabels = {
  SATISFIED: 'Met',
  BLOCKING: 'Blocks the claim',
  OPEN_CONDITION: 'Needs attention',
  MISSING_INFORMATION: 'Information missing',
  NOT_ASSESSABLE: 'Could not check',
  NOT_APPLICABLE: 'Does not apply',
} as const satisfies Record<CheckOutcome, string>;

const ruleStatusLabels = {
  APPLIES_VERIFIED: 'Applies (verified)',
  APPLIES_NOT_VERIFIED: 'Applies, not yet verified',
  DOES_NOT_APPLY: 'Does not apply',
  APPLICABILITY_UNKNOWN: 'Not known whether it applies',
} as const satisfies Record<RuleStatus, string>;

const ruleIdLabels = {
  WAITING_PERIOD_INITIAL_MAX: 'Maximum initial waiting period',
  WAITING_PERIOD_SPECIFIC_ILLNESS_MAX: 'Maximum waiting period for specific illnesses',
  WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX: 'Maximum waiting period for pre-existing diseases',
  MORATORIUM_PERIOD: 'Moratorium period',
  PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES: 'Charges exempt from proportionate deduction',
} as const satisfies Record<RuleId, string>;

const rejectionBasisLabels = {
  POLICY_NOT_ACTIVE: 'Policy not active',
  WAITING_PERIOD: 'Waiting period',
  PRE_EXISTING_DISEASE: 'Pre-existing disease',
  NON_DISCLOSURE: 'Non-disclosure',
  EXCLUSION: 'Exclusion',
  SUM_INSURED_EXHAUSTED: 'Sum insured used up',
  OTHER: 'Other reason',
} as const satisfies Record<RejectionBasis, string>;

const fieldNameLabels = {
  PATIENT_NAME: 'Patient name',
  POLICYHOLDER_NAME: 'Policyholder name',
  POLICY_NUMBER: 'Policy number',
  HOSPITAL_NAME: 'Hospital name',
  ADMISSION_DATE: 'Admission date',
  DISCHARGE_DATE: 'Discharge date',
  LENGTH_OF_STAY_DAYS: 'Length of stay (days)',
  DIAGNOSIS: 'Diagnosis',
  TREATMENT: 'Treatment',
  TOTAL_AMOUNT: 'Total amount',
  POLICY_START_DATE: 'Policy start date',
  POLICY_END_DATE: 'Policy end date',
} as const satisfies Record<FieldName, string>;

const policyTermLabels = {
  CONTINUOUS_COVER_SINCE: 'Continuous cover start date',
  SUM_INSURED: 'Sum insured',
  ROOM_RENT_LIMIT_PER_DAY: 'Room rent limit per day',
  CO_PAYMENT_PERCENT: 'Co-payment',
  SUB_LIMIT: 'Sub-limit',
  INITIAL_WAITING_PERIOD: 'Initial waiting period',
  SPECIFIC_ILLNESS_WAITING_PERIOD: 'Specific illness waiting period',
  PRE_EXISTING_DISEASE_WAITING_PERIOD: 'Pre-existing disease waiting period',
} as const satisfies Record<PolicyTermName, string>;

const findingTypeLabels = {
  POLICY_STATUS: 'Policy status',
  COVERAGE_CONTINUITY: 'Continuity of cover',
  WAITING_PERIOD: 'Waiting period',
  MORATORIUM: 'Moratorium',
  EXCLUSION: 'Exclusion',
  SUM_INSURED: 'Sum insured',
  SUB_LIMIT: 'Sub-limit',
  ROOM_RENT: 'Room rent',
  CO_PAYMENT: 'Co-payment',
  NON_PAYABLE_ITEMS: 'Non-payable items',
  PAYABLE_ESTIMATE: 'Payable estimate',
  DOCUMENT_CONSISTENCY: 'Document consistency',
} as const satisfies Record<FindingType, string>;

/** Plain-words wording for each reason code (the backend sends codes, never sentences). */
const reasonTexts = {
  TREATMENT_DATE_MISSING: 'The treatment date is missing, so this could not be checked.',
  POLICY_PERIOD_MISSING: 'The policy period could not be found in the policy.',
  POLICY_ACTIVE_ON_TREATMENT_DATE: 'The policy was active on the treatment date.',
  TREATMENT_BEFORE_POLICY_START: 'The treatment date is before the policy started.',
  TREATMENT_AFTER_POLICY_END: 'The treatment date is after the policy ended.',
  COVERAGE_BREAK_RECORDED: 'The policy records a break in cover.',
  PORTED_COVERAGE_RECORDED: 'The policy records cover carried over from another insurer.',
  CONTINUOUS_COVER_START_MISSING:
    'The date continuous cover started could not be found, so waiting periods could not be checked.',
  WAITING_PERIOD_APPLICABILITY_UNKNOWN: 'It is not clear whether this waiting period applies.',
  WAITING_PERIOD_DOES_NOT_APPLY: 'This waiting period does not apply to this treatment.',
  WAITING_PERIOD_LIFTED_FOR_ACCIDENT:
    'The policy does not apply this waiting period to accidents, and your papers mention one.',
  WAITING_PERIOD_COMPLETE: 'The waiting period appears to be complete.',
  WAITING_PERIOD_NOT_COMPLETE: 'The waiting period does not appear to be complete yet.',
  WAITING_PERIOD_CAPPED_BY_RULE:
    'The policy states a longer waiting period than the rule allows; the rule limit was used.',
  WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE:
    'The result depends on a rule that has not been verified yet.',
  WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK:
    'The result depends on how the recorded break in cover is treated.',
  MORATORIUM_NOT_RELEVANT: 'The moratorium does not affect this case.',
  MORATORIUM_REACHED: 'The policy appears to have reached the moratorium period.',
  MORATORIUM_NOT_REACHED: 'The policy does not appear to have reached the moratorium period.',
  MORATORIUM_FRAUD_EXCEPTION: 'The moratorium does not protect against proven fraud.',
  RULE_NOT_VERIFIED: 'This depends on a rule that has not been verified yet.',
  RULE_APPLICABILITY_UNKNOWN: 'It is not known whether this rule applies.',
  RULE_DOES_NOT_APPLY: 'This rule does not apply here.',
  EXCLUSION_APPLIES: 'A policy exclusion appears to cover this treatment.',
  EXCLUSION_MAY_APPLY: 'A policy exclusion may cover this treatment. Please check the clause.',
  SUM_INSURED_EXHAUSTED: 'The sum insured appears to be used up.',
  AMOUNT_EXCEEDS_SUM_INSURED: 'The amount is more than the remaining sum insured.',
  WITHIN_SUM_INSURED: 'The amount is within the sum insured.',
  SUB_LIMIT_EXCEEDED: 'The amount is more than the sub-limit for this treatment.',
  ROOM_RENT_EXCEEDS_LIMIT: 'The room rent is more than the policy limit.',
  ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE:
    'Because the room rent is over the limit, other charges may be reduced in proportion.',
  CO_PAYMENT_APPLIES: 'A co-payment applies, so you pay part of the bill.',
  NON_PAYABLE_ITEMS_PRESENT: 'The bill includes items the policy may not pay for.',
  CLAIM_AMOUNT_MISSING: 'The claim amount is missing, so limits could not be checked.',
  ROOM_RENT_DETAILS_MISSING:
    'Room rent details are missing, so the room rent limit was not checked.',
  VALUES_AGREE: 'The documents agree.',
  VALUES_DIFFER_IN_FORM: 'The values look the same but are written differently. Please confirm.',
  VALUES_CONFLICT: 'The documents give different values.',
  VALUE_MISSING_IN_A_DOCUMENT: 'The value is missing from one of the documents.',
  TEXT_DIFFERS_NEEDS_REVIEW: 'The wording differs between documents and needs a manual check.',
  STAY_LENGTH_DISAGREES_WITH_DATES:
    'The number of days billed does not match the admission and discharge dates.',
  DATE_OUTSIDE_POLICY_PERIOD: 'A date falls outside the policy period.',
} as const satisfies Record<ReasonCode, string>;

const errorTitles = {
  NOT_FOUND: 'We could not find that. It may have been deleted.',
  INVALID_INPUT: 'Some details are missing or not valid. Please check and try again.',
  UNSUPPORTED_FILE_TYPE: 'Only PDF files can be uploaded.',
  FILE_TOO_LARGE: 'A file is too large, or too many files were uploaded.',
  UNREADABLE_DOCUMENT:
    'We could not read one of the files. Upload a clear PDF that is not password-protected.',
  CONFLICT: 'This could not be done because the case has changed. Please reload and try again.',
  RULE_NOT_VERIFIED: 'This result depends on a rule that has not been verified yet.',
  EXTERNAL_SERVICE_UNAVAILABLE:
    'A service the tool needs is unavailable right now. Please try again in a few minutes.',
  RATE_LIMITED: 'Too many requests right now. Please wait a minute and try again.',
  AI_DAILY_LIMIT_REACHED:
    'The free AI limit for today is used up. Please try again tomorrow. You can still look at the plans on the home page.',
  AI_CREDITS_EXHAUSTED:
    'The AI assistant is unavailable because its usage credit has run out. Please contact the administrator.',
  INVALID_MODEL_OUTPUT: 'The AI assistant gave an answer we could not use. Please try again.',
  CONFIGURATION_ERROR: 'The tool is not set up correctly. Please contact the administrator.',
  INTERNAL_ERROR: 'Something went wrong on our side. Please try again.',
  NETWORK_ERROR: 'We could not reach the server. Check your connection and try again.',
  UNEXPECTED_RESPONSE: 'Something went wrong. Please try again.',
} as const satisfies Record<ErrorCode, string>;

/** Shown only where the backend sends no text: failed checks, and messages saved before the AI worded every reply. */
const chatOutcomeTexts = {
  NOT_IN_CASE:
    'I could not find that in this analysis or your policy. I can only answer questions about this case.',
  NEW_ANALYSIS_NEEDED:
    'I can only explain this result. To see what changes with a different date, amount or document, please run a new analysis with those details.',
  ADVICE:
    'I cannot give medical or legal advice, or predict what the insurer will decide. Please ask your doctor, a lawyer or the insurer. I can explain what the documents say.',
  SMALL_TALK: 'Happy to help. What would you like to know?',
  GREETING:
    'Hello! I can explain the insurance plans on this website, such as what they cover, waiting periods and prices, and help you find plans that fit your needs. What would you like to know?',
  GREETING_NO_PLANS:
    'Hello! I can explain insurance plans and help you find ones that fit, but no plans have been published here yet. You can already check a claim: start an analysis on the home page, or open a saved case and ask me about its result.',
  GREETING_CLAIM:
    'Hello! I can explain this result, what your policy says and your next steps. What would you like to know?',
  NOT_IN_PLANS:
    'I could not find that in the insurers’ documents that I have. Please ask the insurer.',
  PLAN_CHOICE:
    'I need to know something about you to suggest a plan: who it is for, how much cover you want or your yearly budget. You can also ask how the plans differ, for example in waiting periods or room limits.',
  NEEDS_CLAIM:
    'Here I can only answer about the plans on this website. To ask about your own claim, open its result under Saved cases, or start an analysis on the home page.',
  NO_PLANS:
    'No insurance plans have been published here yet, so I have nothing to answer from. You can still check a claim from the home page.',
  NOT_CONFIRMED:
    'I could not back up my answer with the documents, so I am not showing it. Please try asking in a different way.',
  ASK_NEEDS: 'Please tell me a little more.', // normally replaced by the question itself
  SUGGESTED: 'These plans fit what you told me:',
  NO_PLAN_FITS: 'None of the plans on this website fits what you told me.',
} as const satisfies Partial<Record<ChatOutcome, string>>;

const suggestionTexts = {
  needs: {
    adult: 'adult',
    child: 'child',
    person: (kind: string, age: number | null) =>
      age === null ? `${kind} (age not told)` : `${kind} aged ${String(age)}`,
    people: (people: string) => `For: ${people}`,
    cover: (amount: string) => `Cover: ${amount}`,
    budget: (amount: string) => `Budget: ${amount} a year`,
    illness: 'Someone has an existing illness',
    noIllness: 'No existing illness',
  },
  cover: (amount: string) => `${amount} cover`,
  priceIn: (area: string, gst: string) => `${area}. ${gst}.`,
  noPrice: 'No published price for what you told me. Get a quote from the insurer.',
  results: { FITS: 'Fits', WATCH: 'Watch out', NOT_CHECKED: 'Not checked' },
  rules: {
    AGES: 'Ages that can join',
    COVER: 'Cover amount',
    FAMILY: 'Who can be covered',
    BUDGET: 'Your yearly budget',
    ILLNESS_WAIT: 'Wait for existing illnesses',
    PREFERENCE: 'What matters to you',
  } satisfies Record<SuggestionRule, string>,
  overBudget: 'Costs more than your yearly budget',
  budgetOnlyIn: (areas: string) => `Within your yearly budget only in: ${areas}`,
  quote: (words: string) => `“${words}”`,
  shown: (shown: number, fitting: number) =>
    `Showing ${String(shown)} of ${String(fitting)} plans that fit. The others are on the home page.`,
  reminder:
    'Chosen by fixed rules from the insurers’ public documents. This is not a quality rating. Read the policy and confirm the price with the insurer before you buy.',
  change: 'You can change anything, for example “and for 20 lakh cover?”',
  ruledOutBy: {
    AGES: 'Most were left out because of the ages.',
    COVER: 'Most were left out because their cover is too low.',
    FAMILY: 'Most were left out because of who they can cover.',
  } as Readonly<Partial<Record<SuggestionRule, string>>>,
} as const;

const chatExamples = {
  PRE_CLAIM: [
    'Why did I get this result?',
    'How much will I have to pay myself?',
    'What should I do next?',
  ],
  POST_CLAIM: [
    'Why was my claim rejected?',
    'Is the insurer’s reason correct?',
    'What should I do next?',
  ],
} as const satisfies Record<CaseStage, readonly string[]>;

export const strings = {
  /** Number and date formatting for India. */
  locale: { language: 'en-IN', currency: 'INR' },
  app: {
    name: 'Health Insurance Claim Intelligence',
    tagline: 'Understand your health insurance claim before you submit it, and after a rejection.',
    mainNavLabel: 'Main navigation',
  },
  nav: {
    home: 'Home',
    preClaim: 'Pre-claim',
    postClaim: 'Post-claim',
  },
  banner: {
    urgentTreatment: 'Do not delay urgent treatment while using this tool.',
  },
  disclaimer: {
    title: 'Please read',
    guidanceOnly:
      'This tool gives guidance only. It is not legal or medical advice, and the insurer makes the claim decision.',
  },
  common: {
    loading: 'Loading…',
    analysing: 'Analysing your documents. This can take a few minutes…',
    retry: 'Try again',
    remove: 'Remove',
    yes: 'Yes',
    no: 'No',
    notSure: 'Not sure',
    notAvailable: 'Not available',
    optional: '(optional)',
    page: (page: number) => `page ${String(page)}`,
    pages: (count: number) => `${String(count)} pages`,
  },
  home: {
    preClaimTitle: 'Pre-claim analysis',
    preClaimText:
      'Planning a treatment? Check what your policy covers, waiting periods, likely deductions and the documents you need.',
    preClaimAction: 'Start pre-claim analysis',
    postClaimTitle: 'Post-claim analysis',
    postClaimText:
      'Claim rejected? Check the insurer’s reason against your policy and papers, and see your next steps.',
    postClaimAction: 'Start post-claim analysis',
  },
  plans: {
    title: 'Health insurance plans',
    intro:
      'Read from the insurers’ own public documents and listed by insurer name. We do not sell or rank plans. Confirm everything with the insurer before you buy.',
    empty: 'No plans have been published yet.',
    filters: 'Filter plans',
    search: 'Search plans',
    insurer: 'Insurer',
    anyInsurer: 'All insurers',
    cover: 'Cover of at least',
    anyCover: 'Any cover',
    family: 'Who it is for',
    anyFamily: 'Anyone',
    pricedOnly: 'Price available',
    shown: (shown: number, total: number) => `Showing ${String(shown)} of ${String(total)} plans`,
    noMatch: 'No plan matches. A plan whose document does not state a detail is left out.',
    clear: 'Clear filters',
    coverAmount: 'Cover',
    coverRange: (from: string, to: string) => `${from} to ${to}`,
    notStated: 'Not found in the document',
    aYear: 'a year',
    priceExample: (age: number, cover: string) => `Example: age ${String(age)}, ${cover} cover`,
    gstIncluded: 'GST included',
    gstExcluded: 'GST not included',
    gstNotStated: 'The document does not say whether GST is included',
    noPrice: 'Price not available here',
    noPriceHint: 'Get a quote from the insurer.',
    ask: 'Ask about it',
    askAbout: (name: string) => `Ask about ${name}`,
    details: 'Details',
    detailsOf: (name: string) => `Details of ${name}`,
    checked: (date: string) => `Checked ${date}`,
    outdated: 'May be out of date',
    back: 'All plans',
    code: 'Product code (UIN)',
    documents: 'Insurer’s documents',
    opensNewTab: '(opens in a new tab)',
    quote: (words: string) => `“${words}”`,
    sourceIn: (title: string, page: string) => `${title}, ${page}`,
    prices: 'Prices',
    pricesNote: 'Yearly price by age and cover, exactly as in the insurer’s table.',
    priceArea: 'Where you live',
    priceAge: 'Show only this age',
    ageColumn: 'Age',
    ageAndAbove: (age: number) => `${String(age)} and above`,
    ageBand: (from: number, to: number) => `${String(from)} to ${String(to)}`,
    noAge: 'The table has no price for this age.',
    notOffered: 'Not offered',
    lakh: (count: string) => `₹${count} lakh`,
    crore: (count: string) => `₹${count} crore`,
  },
  cases: {
    title: 'Saved cases',
    empty: 'No saved cases yet. Cases appear here after an analysis.',
    loadError: 'Saved cases could not be loaded.',
    columns: {
      created: 'Created',
      stage: 'Type',
      treatment: 'Treatment',
      result: 'Result',
      documents: 'Documents',
      actions: 'Actions',
    },
    open: 'Open',
    delete: 'Delete',
    deleting: 'Deleting…',
    confirmDelete:
      'Delete this case? Its documents, findings and report are removed and cannot be recovered.',
    noTreatment: 'Not given',
    noResult: 'No result',
    caseTitle: (stage: string) => `${stage} case`,
    notAnalysed: 'This case has no result. The analysis did not finish.',
    backHome: 'Back to home',
  },
  policy: {
    legend: 'Your policy',
    upload: 'Upload the policy PDF',
    stored: 'Use a policy uploaded before',
    storedEmpty: 'No policies have been uploaded before. Upload the policy PDF instead.',
    storedLoadError: 'Stored policies could not be loaded. Upload the policy PDF instead.',
    storedSelect: 'Choose a stored policy',
    storedOption: (fileName: string, pages: string) => `${fileName} (${pages})`,
    required: 'Upload the policy PDF or choose a stored policy.',
    indexed: 'Policy indexed',
    policyId: 'Policy ID',
    pageCount: 'Pages',
    pageCountReused: 'Already indexed earlier',
  },
  papers: {
    legend: 'Claim papers',
    hint: 'Upload each paper as a PDF and say what it is, for example the hospital bill, discharge summary or ID proof.',
    documentType: (fileName: string) => `Document type for ${fileName}`,
    empty: 'No claim papers added.',
  },
  dropzone: {
    choose: 'Choose PDF file',
    chooseMany: 'Choose PDF files',
    dragHint: 'or drag and drop here',
    onlyPdf: (fileName: string) => `${fileName} is not a PDF. Only PDF files can be uploaded.`,
  },
  preClaim: {
    title: 'Pre-claim analysis',
    intro:
      'Upload your policy and claim papers, and tell us about the planned treatment. We check waiting periods, exclusions and limits against your policy.',
    detailsLegend: 'Treatment details',
    treatment: 'Planned treatment or diagnosis',
    treatmentHint: 'For example: cataract surgery, or knee replacement.',
    plannedDate: 'Planned treatment date',
    estimatedCost: 'Estimated cost (₹)',
    roomRentPerDay: 'Room rent per day (₹)',
    stayDays: 'Expected stay (days)',
    preExistingCondition: 'Is this for a condition you had before the policy started?',
    accident: 'This treatment is needed because of an accident',
    nonDisclosureConcern: 'I am worried something was not declared when the policy was bought',
    submit: 'Analyse',
    consistencyLink: 'Only check that my papers agree with each other',
    treatmentRequired: 'Enter the planned treatment or diagnosis.',
    amountInvalid: 'Enter an amount of zero or more, with at most two decimal places.',
    daysInvalid: 'Enter a whole number of days, zero or more.',
  },
  consistency: {
    title: 'Consistency check',
    intro:
      'Compare names, policy numbers, dates and amounts across your claim papers. Nothing is saved.',
    submit: 'Check my papers',
    papersRequired: 'Add at least one claim paper to check.',
    resultTitle: 'Results',
    empty: 'No fields could be compared across these papers.',
    columns: {
      field: 'Field',
      documentA: 'Document A',
      documentB: 'Document B',
      status: 'Status',
    },
    noValue: 'Not found',
    similarity: (score: number) => `Similarity ${String(score)}%`,
    backToPreClaim: 'Back to pre-claim analysis',
  },
  postClaim: {
    title: 'Post-claim analysis',
    intro:
      'Upload the rejection letter, your policy and your claim papers. We check each statement in the letter against your papers and policy.',
    letterLegend: 'Rejection letter',
    letterRequired: 'Upload the rejection letter.',
    detailsLegend: 'About the treatment',
    treatment: 'Treatment or diagnosis',
    preExistingCondition: 'Was this for a condition you had before the policy started?',
    roomRentPerDay: 'Room rent per day (₹)',
    submit: 'Analyse',
  },
  result: {
    preClaimTitle: 'Pre-claim result',
    postClaimTitle: 'Post-claim result',
    likelihood: 'Estimated likelihood',
    outcome: 'Result',
    estimatedPayable: 'Estimated payable',
    likelyDeductions: 'Likely deductions',
    findingsCount: 'Findings',
    alertsTitle: 'Alerts',
    findingsTitle: 'Findings',
    findingsEmpty: 'No findings for this case.',
    checklistTitle: 'Documents checklist',
    checklistEmpty: 'No document list is configured for this case.',
    checklistProvided: 'Provided',
    checklistMissing: 'Missing',
    checklistNotUploaded: 'Keep ready (not uploaded here)',
    consistencyTitle: 'Consistency of your papers',
    missingEvidenceTitle: 'Missing evidence',
    nextStepsTitle: 'Next steps',
    termsNotFoundTitle: 'Policy terms not found',
    termsNotFoundText:
      'These terms could not be found in the policy, so related checks may be incomplete:',
    unverifiedRulesTitle: 'Rules not yet verified',
    unverifiedRulesText:
      'These rules have not been checked against official IRDAI or Insurance Ombudsman texts. Results that depend on them are shown as uncertain:',
    insurerReasonTitle: 'Insurer’s reason',
    insurerReasonMissing: 'The reason could not be found in the letter.',
    explanationTitle: 'In plain words',
    explanationEmpty: 'No plain-words explanation is available for this case.',
    letterAuditTitle: 'Letter audit',
    letterAuditEmpty: 'No statements could be read from the letter.',
    letterAuditColumns: {
      statement: 'Statement in the letter',
      basis: 'Reason type',
      clause: 'Clause cited',
      status: 'Check',
      evidence: 'Where',
    },
    grievanceTitle: 'Draft grievance letter',
    grievanceHint:
      'Review and edit this draft before sending it. Add your own details where needed.',
    grievanceNone: 'No draft letter: a draft is written only when there are grounds to challenge.',
    versions: (rules: string, config: string) => `Rules version ${rules} · configuration ${config}`,
  },
  chat: {
    title: 'Insurance assistant',
    askClaim: 'Ask about this result',
    askPlan: 'Ask about this plan',
    askPlans: 'Ask about the plans',
    close: 'Close chat',
    about: 'About',
    allPlans: 'Ask about all plans',
    claim: {
      subtitle: 'Answers from your report, your policy and the plans shown',
      empty: 'Ask a question about this result, your policy or the next steps. For example:',
      answering: 'Checking your result and policy…',
      note: 'Do not type names, phone numbers or medical records. Answers explain this result and do not change it. The conversation is saved with the case.',
      ownSource: 'Your analysis result',
    },
    plans: {
      subtitle: 'Answers from the insurers’ own documents',
      empty: 'Ask about any plan on this website. For example:',
      answering: 'Checking the insurers’ documents…',
      note: 'Do not type names, phone numbers or medical records. Confirm answers with the insurer before you buy.',
      ownSource: 'The list of plans on this website',
    },
    examples: chatExamples,
    planExamples: [
      'What does this plan cover?',
      'What is not covered?',
      'How long must I wait for existing illnesses?',
    ],
    skip: 'Skip',
    suggestions: suggestionTexts,
    plansExamples: [
      'Which plan should I take?',
      'Which plans cover maternity?',
      'What are the waiting periods for existing illnesses?',
    ],
    clear: 'Clear chat',
    confirmClear: 'Delete this conversation? This cannot be undone.',
    logLabel: 'Questions and answers',
    question: 'Your question',
    placeholder: 'Type your question…',
    send: 'Send',
    you: 'You',
    assistant: 'Assistant',
    sourcesCount: (count: number) => `Sources (${String(count)})`,
    planSource: (plan: string, insurer: string, document: string) =>
      `${plan} (${insurer}): ${document}`,
    outcomes: chatOutcomeTexts,
    generalNote:
      'General explanation, not from an insurer’s document. Your policy’s own words decide.',
  },
  finding: {
    pleaseConfirm: 'Please confirm',
    deduction: 'Possible deduction',
    sources: 'Sources',
    rules: 'Rules used',
    details: 'Details',
    more: 'Details and rules',
    noSources: 'No source',
    policySource: (page: string) => `Policy, ${page}`,
    documentSource: (documentType: string, page: string) => `${documentType}, ${page}`,
    section: (section: string) => `section “${section}”`,
  },
  /** Labels for finding detail keys sent by the backend; keys without a label are not shown. */
  detailLabels: {
    treatment_date: 'Treatment date',
    policy_start: 'Policy start',
    policy_end: 'Policy end',
    break_start: 'Break in cover from',
    break_end: 'Break in cover until',
    continuous_cover_since: 'Continuous cover since',
    reference_date: 'Checked on',
    eligible_from: 'Eligible from',
    completed_months: 'Months completed',
    required: 'Required',
    required_unit: 'Unit',
    cap: 'Rule limit',
    cap_unit: 'Rule limit unit',
    cap_rule_status: 'Rule limit status',
    moratorium: 'Moratorium',
    moratorium_unit: 'Moratorium unit',
    rule_status: 'Rule status',
    exclusion: 'Exclusion',
    sum_insured_remaining: 'Sum insured remaining',
    sub_limit: 'Sub-limit',
    co_payment_percent: 'Co-payment (%)',
    charged_per_day: 'Room rent charged per day',
    limit_per_day: 'Room rent limit per day',
    exempt_categories: 'Charges not reduced',
    exempt_categories_rule_status: 'Exempt charges rule status',
    item_count: 'Items',
    days: 'Days',
    field: 'Field',
    similarity: 'Similarity (%)',
  } as Readonly<Record<string, string>>,
  /** Labels for code-like detail values (units and statuses). */
  detailValueLabels: {
    MONTHS: 'months',
    DAYS: 'days',
    PERCENT: 'percent',
    AMOUNT_INR: 'rupees',
    CATEGORY_LIST: 'list',
    true: 'Yes',
    false: 'No',
  } as Readonly<Record<string, string>>,
  labels: {
    documentType: documentTypeLabels,
    stage: stageLabels,
    caseStatus: caseStatusLabels,
    likelihood: likelihoodLabels,
    postClaimResult: postClaimResultLabels,
    consistencyStatus: consistencyStatusLabels,
    letterAuditStatus: letterAuditStatusLabels,
    checkOutcome: checkOutcomeLabels,
    ruleStatus: ruleStatusLabels,
    ruleId: ruleIdLabels,
    rejectionBasis: rejectionBasisLabels,
    fieldName: fieldNameLabels,
    policyTerm: policyTermLabels,
    findingType: findingTypeLabels,
  },
  reasons: reasonTexts,
  notFound: {
    title: 'Page not found',
    backHome: 'Go to the home page',
  },
  errors: {
    byCode: errorTitles,
    fieldProblems: 'Please check:',
    /** Request field names (as the API reports them) shown with validation problems. */
    inputFields: {
      treatment: 'Treatment',
      plannedDate: 'Planned treatment date',
      estimatedCost: 'Estimated cost',
      roomRentPerDay: 'Room rent per day',
      stayDays: 'Expected stay',
      preExistingCondition: 'Pre-existing condition',
      accident: 'Accident',
      nonDisclosureConcern: 'Non-disclosure concern',
      policy: 'Policy',
      policyId: 'Stored policy',
      documents: 'Claim papers',
      documentTypes: 'Document types',
    } as Readonly<Record<string, string>>,
    network: errorTitles.NETWORK_ERROR,
    unexpected: errorTitles.UNEXPECTED_RESPONSE,
    missingApiBaseUrl: 'The API address is not configured (VITE_API_BASE_URL).',
    dailyLimitUntil: (time: string) =>
      `The free AI limit for today is used up. Please try again after ${time}. You can still look at the plans on the home page.`,
    requestId: (id: string) => `Reference: ${id}`,
  },
} as const;
