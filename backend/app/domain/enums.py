"""Every status, band, type and code used by the domain. Never use raw strings for these."""

from __future__ import annotations

from enum import StrEnum


class CaseStage(StrEnum):
    PRE_CLAIM = "PRE_CLAIM"
    POST_CLAIM = "POST_CLAIM"


class CaseStatus(StrEnum):
    CREATED = "CREATED"
    ANALYSED = "ANALYSED"
    FAILED = "FAILED"


class DocumentType(StrEnum):
    POLICY = "POLICY"
    REJECTION_LETTER = "REJECTION_LETTER"
    HOSPITAL_BILL = "HOSPITAL_BILL"
    DISCHARGE_SUMMARY = "DISCHARGE_SUMMARY"
    ID_PROOF = "ID_PROOF"
    CLAIM_FORM = "CLAIM_FORM"
    OTHER = "OTHER"


class SourceKind(StrEnum):
    """Where a finding's evidence lives: a policy page, or a claim document and page."""

    POLICY = "POLICY"
    DOCUMENT = "DOCUMENT"


class FieldName(StrEnum):
    """Fields extracted from claim papers and compared across documents."""

    PATIENT_NAME = "PATIENT_NAME"
    POLICYHOLDER_NAME = "POLICYHOLDER_NAME"
    POLICY_NUMBER = "POLICY_NUMBER"
    HOSPITAL_NAME = "HOSPITAL_NAME"
    ADMISSION_DATE = "ADMISSION_DATE"
    DISCHARGE_DATE = "DISCHARGE_DATE"
    LENGTH_OF_STAY_DAYS = "LENGTH_OF_STAY_DAYS"
    DIAGNOSIS = "DIAGNOSIS"
    TREATMENT = "TREATMENT"
    TOTAL_AMOUNT = "TOTAL_AMOUNT"
    POLICY_START_DATE = "POLICY_START_DATE"
    POLICY_END_DATE = "POLICY_END_DATE"


class FieldKind(StrEnum):
    """How a field's values are compared."""

    PERSON_NAME = "PERSON_NAME"
    IDENTIFIER = "IDENTIFIER"
    FREE_TEXT = "FREE_TEXT"
    DATE = "DATE"
    AMOUNT = "AMOUNT"
    DAY_COUNT = "DAY_COUNT"


class PolicyTermName(StrEnum):
    """Policy terms read from the policy itself (as written), then parsed in code."""

    CONTINUOUS_COVER_SINCE = "CONTINUOUS_COVER_SINCE"
    SUM_INSURED = "SUM_INSURED"
    ROOM_RENT_LIMIT_PER_DAY = "ROOM_RENT_LIMIT_PER_DAY"
    CO_PAYMENT_PERCENT = "CO_PAYMENT_PERCENT"
    SUB_LIMIT = "SUB_LIMIT"
    INITIAL_WAITING_PERIOD = "INITIAL_WAITING_PERIOD"
    SPECIFIC_ILLNESS_WAITING_PERIOD = "SPECIFIC_ILLNESS_WAITING_PERIOD"
    PRE_EXISTING_DISEASE_WAITING_PERIOD = "PRE_EXISTING_DISEASE_WAITING_PERIOD"


class TermKind(StrEnum):
    """How a policy term's text is parsed."""

    DATE = "DATE"
    AMOUNT = "AMOUNT"
    PERCENT = "PERCENT"
    DURATION = "DURATION"


class RetrievalTopic(StrEnum):
    """Parts of the policy searched for during an analysis (queries live in config)."""

    WAITING_PERIODS = "WAITING_PERIODS"
    SPECIFIC_ILLNESS = "SPECIFIC_ILLNESS"
    EXCLUSIONS = "EXCLUSIONS"
    ROOM_RENT = "ROOM_RENT"
    CO_PAYMENT_SUB_LIMIT = "CO_PAYMENT_SUB_LIMIT"
    MORATORIUM = "MORATORIUM"


class PolicyQuestion(StrEnum):
    """Yes/no questions put to a retrieved clause through the verifier (statements in config)."""

    SPECIFIC_ILLNESS_LISTED = "SPECIFIC_ILLNESS_LISTED"
    ACCIDENT_EXEMPT_FROM_INITIAL_WAITING = "ACCIDENT_EXEMPT_FROM_INITIAL_WAITING"
    ACCIDENT_EXEMPT_FROM_SPECIFIC_ILLNESS_WAITING = "ACCIDENT_EXEMPT_FROM_SPECIFIC_ILLNESS_WAITING"
    TREATMENT_EXCLUDED = "TREATMENT_EXCLUDED"
    MORATORIUM_CLAUSE = "MORATORIUM_CLAUSE"
    PROPORTIONATE_DEDUCTION_CLAUSE = "PROPORTIONATE_DEDUCTION_CLAUSE"
    CLAUSE_SUPPORTS_STATEMENT = "CLAUSE_SUPPORTS_STATEMENT"
    ACCIDENT_IN_CLAIM_PAPERS = "ACCIDENT_IN_CLAIM_PAPERS"  # put to the claim papers, not a clause


class AuditAction(StrEnum):
    CASE_CREATED = "CASE_CREATED"
    POLICY_INDEXED = "POLICY_INDEXED"
    POLICY_REUSED = "POLICY_REUSED"
    ANALYSIS_COMPLETED = "ANALYSIS_COMPLETED"
    ANALYSIS_FAILED = "ANALYSIS_FAILED"


# ---------------------------------------------------------------- questions about a case


class ChatOutcome(StrEnum):
    """How a chat question was handled. The language model words every reply in
    MODEL_WORDED_OUTCOMES; the frontend words the others, and those of older messages."""

    ANSWERED = "ANSWERED"
    NOT_IN_CASE = "NOT_IN_CASE"
    NEW_ANALYSIS_NEEDED = "NEW_ANALYSIS_NEEDED"
    ADVICE = "ADVICE"
    SMALL_TALK = "SMALL_TALK"
    EXPLAINED = "EXPLAINED"  # an insurance word or how insurance works in general, without a source
    OFF_TOPIC = "OFF_TOPIC"  # nothing to do with health insurance
    UNCLEAR = "UNCLEAR"  # cannot be understood: the reply asks what is meant
    UNSAFE = "UNSAFE"  # asks for something harmful, dishonest or abusive: refused
    URGENT = "URGENT"  # someone may be in danger: the reply gives a number to call
    GREETING = "GREETING"  # older messages only, like the two below
    GREETING_NO_PLANS = "GREETING_NO_PLANS"
    GREETING_CLAIM = "GREETING_CLAIM"
    NOT_IN_PLANS = "NOT_IN_PLANS"  # not stated in the documents of the plans on the website
    PLAN_CHOICE = "PLAN_CHOICE"  # asks which plan to take
    NEEDS_CLAIM = "NEEDS_CLAIM"  # about the user's own claim, asked outside a claim's page
    PLAN_LIST = "PLAN_LIST"  # older messages only: a list made without the language model
    NO_PLANS = "NO_PLANS"  # no plan is published yet
    ASK_NEEDS = "ASK_NEEDS"  # the chat asks what the visitor needs, to suggest plans
    SUGGESTED = "SUGGESTED"  # plans that fit the needs
    NO_PLAN_FITS = "NO_PLAN_FITS"
    NOT_CONFIRMED = "NOT_CONFIRMED"  # the model's answer failed the evidence checks


# ---------------------------------------------------------------- results


class Likelihood(StrEnum):
    """Pre-claim estimated likelihood band. Never a percentage."""

    LIKELY = "LIKELY"
    UNCERTAIN = "UNCERTAIN"
    UNLIKELY = "UNLIKELY"
    CANNOT_ESTIMATE = "CANNOT_ESTIMATE"


class PostClaimResult(StrEnum):
    APPEARS_JUSTIFIED = "APPEARS_JUSTIFIED"
    GROUNDS_TO_CHALLENGE = "GROUNDS_TO_CHALLENGE"
    CANNOT_ASSESS = "CANNOT_ASSESS"


class ConsistencyStatus(StrEnum):
    CONSISTENT = "CONSISTENT"
    LIKELY_SAME = "LIKELY_SAME"
    MISMATCH = "MISMATCH"
    CANNOT_VERIFY = "CANNOT_VERIFY"


class LetterAuditStatus(StrEnum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    CANNOT_VERIFY = "CANNOT_VERIFY"


class CheckOutcome(StrEnum):
    """Outcome of one rule check, always from the policyholder's point of view.

    - SATISFIED: the condition is met (e.g. waiting period complete).
    - BLOCKING: a confirmed clause blocks the claim (needs sourced facts and no unverified rule).
    - OPEN_CONDITION: needs attention; the result depends on something unresolved.
    - MISSING_INFORMATION: an essential fact is missing; the band cannot be estimated.
    - NOT_ASSESSABLE: a non-essential check could not be done; it does not change the band.
    - NOT_APPLICABLE: the check does not apply to this case.
    """

    SATISFIED = "SATISFIED"
    BLOCKING = "BLOCKING"
    OPEN_CONDITION = "OPEN_CONDITION"
    MISSING_INFORMATION = "MISSING_INFORMATION"
    NOT_ASSESSABLE = "NOT_ASSESSABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


# ---------------------------------------------------------------- rules


class RuleGroup(StrEnum):
    POLICY_STATUS = "POLICY_STATUS"
    WAITING_PERIOD = "WAITING_PERIOD"
    MORATORIUM = "MORATORIUM"
    EXCLUSIONS_LIMITS = "EXCLUSIONS_LIMITS"
    CROSS_DOCUMENT = "CROSS_DOCUMENT"


class RuleId(StrEnum):
    """Regulatory rules the engine knows how to apply. Values live in config/rules/*.yaml."""

    WAITING_PERIOD_INITIAL_MAX = "WAITING_PERIOD_INITIAL_MAX"
    WAITING_PERIOD_SPECIFIC_ILLNESS_MAX = "WAITING_PERIOD_SPECIFIC_ILLNESS_MAX"
    WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX = "WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX"
    MORATORIUM_PERIOD = "MORATORIUM_PERIOD"
    PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES = "PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES"


class RuleUnit(StrEnum):
    MONTHS = "MONTHS"
    DAYS = "DAYS"
    PERCENT = "PERCENT"
    AMOUNT_INR = "AMOUNT_INR"
    CATEGORY_LIST = "CATEGORY_LIST"


class RuleStatus(StrEnum):
    """How a regulatory rule stands for one case."""

    APPLIES_VERIFIED = "APPLIES_VERIFIED"
    APPLIES_NOT_VERIFIED = "APPLIES_NOT_VERIFIED"
    DOES_NOT_APPLY = "DOES_NOT_APPLY"
    APPLICABILITY_UNKNOWN = "APPLICABILITY_UNKNOWN"


class WaitingPeriodKind(StrEnum):
    INITIAL = "INITIAL"
    SPECIFIC_ILLNESS = "SPECIFIC_ILLNESS"
    PRE_EXISTING_DISEASE = "PRE_EXISTING_DISEASE"


class RejectionBasis(StrEnum):
    """Category of the insurer's stated reason, used to pick the relevant checks."""

    POLICY_NOT_ACTIVE = "POLICY_NOT_ACTIVE"
    WAITING_PERIOD = "WAITING_PERIOD"
    PRE_EXISTING_DISEASE = "PRE_EXISTING_DISEASE"
    NON_DISCLOSURE = "NON_DISCLOSURE"
    EXCLUSION = "EXCLUSION"
    SUM_INSURED_EXHAUSTED = "SUM_INSURED_EXHAUSTED"
    OTHER = "OTHER"


class PromptName(StrEnum):
    """Prompt templates in prompts/*.md, loaded by name."""

    EXTRACT_FIELDS = "extract_fields"
    EXPLAIN_CLAUSE = "explain_clause"
    AUDIT_LETTER = "audit_letter"
    VERIFY_FINDING = "verify_finding"
    DRAFT_GRIEVANCE = "draft_grievance"
    ANSWER_QUESTION = "answer_question"
    ANSWER_PLAN_QUESTION = "answer_plan_question"
    READ_PLAN = "read_plan"
    READ_PLAN_NEEDS = "read_plan_needs"


# ---------------------------------------------------------------- findings


class FindingType(StrEnum):
    POLICY_STATUS = "POLICY_STATUS"
    COVERAGE_CONTINUITY = "COVERAGE_CONTINUITY"
    WAITING_PERIOD = "WAITING_PERIOD"
    MORATORIUM = "MORATORIUM"
    EXCLUSION = "EXCLUSION"
    SUM_INSURED = "SUM_INSURED"
    SUB_LIMIT = "SUB_LIMIT"
    ROOM_RENT = "ROOM_RENT"
    CO_PAYMENT = "CO_PAYMENT"
    NON_PAYABLE_ITEMS = "NON_PAYABLE_ITEMS"
    PAYABLE_ESTIMATE = "PAYABLE_ESTIMATE"
    DOCUMENT_CONSISTENCY = "DOCUMENT_CONSISTENCY"


class ReasonCode(StrEnum):
    """Machine-readable reason for a finding. User-facing wording is produced outside the domain."""

    # Policy status and continuity
    TREATMENT_DATE_MISSING = "TREATMENT_DATE_MISSING"
    POLICY_PERIOD_MISSING = "POLICY_PERIOD_MISSING"
    POLICY_ACTIVE_ON_TREATMENT_DATE = "POLICY_ACTIVE_ON_TREATMENT_DATE"
    TREATMENT_BEFORE_POLICY_START = "TREATMENT_BEFORE_POLICY_START"
    TREATMENT_AFTER_POLICY_END = "TREATMENT_AFTER_POLICY_END"
    COVERAGE_BREAK_RECORDED = "COVERAGE_BREAK_RECORDED"
    PORTED_COVERAGE_RECORDED = "PORTED_COVERAGE_RECORDED"
    # Waiting periods
    CONTINUOUS_COVER_START_MISSING = "CONTINUOUS_COVER_START_MISSING"
    WAITING_PERIOD_APPLICABILITY_UNKNOWN = "WAITING_PERIOD_APPLICABILITY_UNKNOWN"
    WAITING_PERIOD_DOES_NOT_APPLY = "WAITING_PERIOD_DOES_NOT_APPLY"
    WAITING_PERIOD_LIFTED_FOR_ACCIDENT = "WAITING_PERIOD_LIFTED_FOR_ACCIDENT"
    WAITING_PERIOD_COMPLETE = "WAITING_PERIOD_COMPLETE"
    WAITING_PERIOD_NOT_COMPLETE = "WAITING_PERIOD_NOT_COMPLETE"
    WAITING_PERIOD_CAPPED_BY_RULE = "WAITING_PERIOD_CAPPED_BY_RULE"
    WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE = "WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE"
    WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK = "WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK"
    # Moratorium
    MORATORIUM_NOT_RELEVANT = "MORATORIUM_NOT_RELEVANT"
    MORATORIUM_REACHED = "MORATORIUM_REACHED"
    MORATORIUM_NOT_REACHED = "MORATORIUM_NOT_REACHED"
    MORATORIUM_FRAUD_EXCEPTION = "MORATORIUM_FRAUD_EXCEPTION"
    RULE_NOT_VERIFIED = "RULE_NOT_VERIFIED"
    RULE_APPLICABILITY_UNKNOWN = "RULE_APPLICABILITY_UNKNOWN"
    RULE_DOES_NOT_APPLY = "RULE_DOES_NOT_APPLY"
    # Exclusions and limits
    EXCLUSION_APPLIES = "EXCLUSION_APPLIES"
    EXCLUSION_MAY_APPLY = "EXCLUSION_MAY_APPLY"
    SUM_INSURED_EXHAUSTED = "SUM_INSURED_EXHAUSTED"
    AMOUNT_EXCEEDS_SUM_INSURED = "AMOUNT_EXCEEDS_SUM_INSURED"
    WITHIN_SUM_INSURED = "WITHIN_SUM_INSURED"
    SUB_LIMIT_EXCEEDED = "SUB_LIMIT_EXCEEDED"
    ROOM_RENT_EXCEEDS_LIMIT = "ROOM_RENT_EXCEEDS_LIMIT"
    ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE = "ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE"
    CO_PAYMENT_APPLIES = "CO_PAYMENT_APPLIES"
    NON_PAYABLE_ITEMS_PRESENT = "NON_PAYABLE_ITEMS_PRESENT"
    CLAIM_AMOUNT_MISSING = "CLAIM_AMOUNT_MISSING"
    ROOM_RENT_DETAILS_MISSING = "ROOM_RENT_DETAILS_MISSING"
    # Cross-document
    VALUES_AGREE = "VALUES_AGREE"
    VALUES_DIFFER_IN_FORM = "VALUES_DIFFER_IN_FORM"
    VALUES_CONFLICT = "VALUES_CONFLICT"
    VALUE_MISSING_IN_A_DOCUMENT = "VALUE_MISSING_IN_A_DOCUMENT"
    TEXT_DIFFERS_NEEDS_REVIEW = "TEXT_DIFFERS_NEEDS_REVIEW"
    STAY_LENGTH_DISAGREES_WITH_DATES = "STAY_LENGTH_DISAGREES_WITH_DATES"
    DATE_OUTSIDE_POLICY_PERIOD = "DATE_OUTSIDE_POLICY_PERIOD"
