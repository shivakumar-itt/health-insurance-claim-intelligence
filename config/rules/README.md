# Regulatory rule files

Regulatory numbers used by the rules engine live here, never in Python code. The backend
loads every `*.yaml` file in this folder at startup (`RULES_DIR` in `.env`) and refuses to start
if any file is invalid.

**Current status: no rule is verified.** Every value is a candidate that still has to be checked
against the official IRDAI text. Until a rule is verified, the engine never uses it for a
confident result (see "How the engine treats unverified rules" below).

| File | Rule ID | Candidate value | Verified |
|---|---|---|---|
| `waiting_periods.yaml` | `WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX` | 36 months | No |
| `waiting_periods.yaml` | `WAITING_PERIOD_SPECIFIC_ILLNESS_MAX` | 36 months | No |
| `waiting_periods.yaml` | `WAITING_PERIOD_INITIAL_MAX` | 30 days | No |
| `moratorium.yaml` | `MORATORIUM_PERIOD` | 60 months | No |
| `limits.yaml` | `PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES` | pharmacy and consumables; implants and medical devices; diagnostics | No |

Policy-specific terms (sum insured, room rent limit, sub-limits, co-payment, the policy's own
waiting periods and exclusions) are **not** here. They come from the uploaded policy, always
with a page reference.

## File format

```yaml
version: "2026.12.11-1"          # bump whenever a value or its metadata changes
rules:
  - id: MORATORIUM_PERIOD         # must be a RuleId known to the engine (app/domain/enums.py)
    name: Moratorium period of continuous coverage
    group: MORATORIUM             # POLICY_STATUS | WAITING_PERIOD | MORATORIUM | EXCLUSIONS_LIMITS | CROSS_DOCUMENT
    value: 60
    unit: MONTHS                  # MONTHS | DAYS (whole numbers), PERCENT | AMOUNT_INR (decimals), CATEGORY_LIST (list)
    source:
      document: IRDAI Master Circular on Health Insurance Business, 29 May 2024
      clause: "4.2"               # exact clause; "TODO(verify): ..." until checked
      url: https://...            # required once verified (https only)
    effective_date: 2024-05-29
    verified: false
    verification: null            # once verified: {verified_on: 2026-12-20, verified_by: "<name/role>"}
    applicability:
      stages: [PRE_CLAIM, POST_CLAIM]
      policy_periods_starting_on_or_after: 2024-05-29   # optional; null = no date condition
      conditions: >-
        Plain statement of when the rule applies.
    notes: >-
      TODO(verify): what still needs checking.
```

Each rule needs an ID, name, value, source (document and clause), effective date, verification
status and applicability conditions. Unknown keys are rejected.

## Rules the loader enforces

- Every `RuleId` the engine uses is present exactly once across all files.
- The value matches the unit (for example, `MONTHS` needs a whole number; YAML `true` is never a number).
- **An unverified rule must carry a `TODO(verify)` note.**
- **A rule can be marked `verified: true` only with evidence:** a `verification` record
  (`verified_on`, `verified_by`), an `https` source URL, and no `TODO(verify)` left anywhere
  in the clause, conditions or notes.

## How to verify a rule

1. Open the official text (IRDAI circular or regulation, or the Insurance Ombudsman rules) from the regulator's own website.
2. Confirm the value, the exact clause number, the effective date, and any transition rule for existing policies.
3. Update `source.clause`, `source.url`, `effective_date` and `applicability` to match the text.
4. Set `verified: true`, add the `verification` record, remove every `TODO(verify)` and bump `version`.
5. Run `make test`. The shipped-files test (`tests/unit/infrastructure/test_yaml_rule_repository.py::TestShippedRuleFiles`)
   currently asserts that *no* rule is verified. Update that test in the same change, so that a rule becoming
   verified is always a deliberate, reviewed decision.

## How the engine treats unverified rules

For each case, a rule resolves to one status: applies and verified, applies but not verified,
does not apply (wrong stage, or a policy period before the cut-off date), or applicability
unknown (no policy period known).

- A finding that is **confident** (`SATISFIED` or `BLOCKING`) may only rely on a rule that
  *applies and is verified*. The domain `Finding` type enforces this, so it cannot be bypassed.
- Where an unverified rule would change the answer, the engine reports an **open condition**
  that names the rule and its status, so the band becomes `UNCERTAIN` and never `LIKELY` or `UNLIKELY`.
- Where the unverified rule would not change the answer (for example, the waiting period is
  incomplete even under the shorter cap), the engine gives the confident result and does not rely on the rule.
