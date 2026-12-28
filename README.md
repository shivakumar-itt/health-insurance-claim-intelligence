# Health Insurance Claim Intelligence Platform

A GenAI web application for **health insurance in India** that helps a policyholder
before a claim (coverage, waiting periods, exclusions, limits, consistency of claim papers,
likelihood band) and after a rejection (clause relied on, plain-language explanation,
letter audit, next steps, grievance draft).

> Guidance only - not legal or medical advice. The insurer makes the claim decision.

**Status:** Phase 6 of 6 complete.
- Phase 1: scaffold, settings, Docker Compose, Alembic baseline, tooling.
- Phase 2: domain layer, rules engine and the regulatory rule files.
- Phase 3: infrastructure adapters (Docling, embeddings, Qdrant, PostgreSQL, file storage,
  language-model adapters) and the prompt templates.
- Phase 4: services and API (cases, policies, consistency, pre-claim, post-claim) and the
  analysis config (`config/analysis.yaml`).
- Phase 5: frontend screens wired to the API.
- Phase 6: evaluation set (20 labelled synthetic cases), runner, retrieval comparison and
  chat-app baseline (see [Evaluation](#evaluation)).
- Addition: questions and answers about a finished analysis (see
  [Questions about a result](#questions-about-a-result)).
- Addition: insurance plans on the home page, one chatbot for the whole site, and plan suggestions
  (see [Insurance plans](#insurance-plans), [Questions about plans](#questions-about-plans) and
  [Plan suggestions](#plan-suggestions)).

## Prerequisites

- Docker Desktop (for PostgreSQL and Qdrant)
- [uv](https://docs.astral.sh/uv/) (installs and manages Python 3.12 for the backend)
- Node.js 20+ and npm
- GNU Make, **or** PowerShell on Windows (`tasks.ps1` has the same targets)

## Setup and run

1. Start Docker Desktop.
2. Install dependencies and create `.env`:
   ```bash
   make setup     # or: ./tasks.ps1 setup
   ```
3. Edit `.env` (copied from `.env.example`; every setting is described there). To run an
   analysis, set the language model: `AI_PROVIDER`, then `OPENROUTER_API_KEY` and
   `OPENROUTER_MODEL` (or the `HUGGINGFACE_*` or `GROQ_*` keys). Pick one fixed model and keep it.
   Everything else has working local defaults. Never commit `.env`.
4. Start everything:
   ```bash
   make run       # or: ./tasks.ps1 run
   ```
   This starts PostgreSQL and Qdrant, applies the migrations, and runs the API
   (`http://127.0.0.1:8000/api`, health at `/api/health`) and the frontend
   (`http://localhost:5173`). The first analysis downloads the Docling and embedding models,
   so it needs internet and takes a few minutes.

Other commands:

```bash
make test      # or: ./tasks.ps1 test    - backend (unit + integration) and frontend tests
make lint      # or: ./tasks.ps1 lint    - ruff, black, mypy, tsc, eslint, prettier
make migrate   # or: ./tasks.ps1 migrate - apply Alembic migrations
```

The commands for insurance plans are under [Insurance plans](#insurance-plans).

Use synthetic documents only while developing and testing. Uploaded files are kept under
`data/uploads` (git-ignored) until their case is deleted.

## Layout

```
backend/    FastAPI app (api -> services -> domain <- infrastructure), Alembic, pytest
frontend/   React + TypeScript + Vite, Vitest
config/     Versioned rule files (config/rules/*.yaml), analysis content (config/analysis.yaml)
            and insurance plan settings (config/plans/*.yaml)
prompts/    LLM prompt templates
```

## Architecture

Layered, with dependencies pointing inward only: `api -> services -> domain <- infrastructure`.
`tests/unit/test_architecture.py` fails the build if the domain imports a framework, the
database or an adapter, or if a service imports an adapter or the API.

| Layer | Folder | Holds |
|---|---|---|
| Domain | `backend/app/domain/` | Enums, value objects, entities, ports (`Protocol`s), and the rules engine. Pure Python, plus python-dateutil and RapidFuzz for calculation only. |
| Services | `backend/app/services/` | Use cases: indexing, retrieval, extraction, clause checks, explanations, letter audit, pre-/post-claim, cases. They depend on ports, never on adapters. |
| Infrastructure | `backend/app/infrastructure/` | Adapters implementing the ports (see the table below). |
| API | `backend/app/api/` | FastAPI routes, schemas, and error mapping. |
| Composition root | `backend/app/container.py` | The only place where concrete adapters are built and wired. |

## Adapters (Phase 3)

| Port | Adapter | Notes |
|---|---|---|
| `DocumentParser` | `parsing/docling_parser.py` | Docling: layout, tables, OCR (RapidOCR). `HybridChunker` sized with the dense model's own tokenizer. Each chunk keeps its first page and heading path. Chunks without page provenance are skipped, never given a guessed page. Remote services are off. |
| `DocumentParser` (plan documents) | `parsing/page_passages.py` | The printed page text cut into passages of at most `CHUNK_MAX_TOKENS`, each within one page. Takes seconds; Docling needed over ten minutes for one illustrated brochure. |
| `DenseEmbedder` | `embeddings/bge_embedder.py` | BAAI/bge-small-en-v1.5 through FastEmbed (ONNX, CPU, local). |
| `SparseEmbedder` | `embeddings/bm25_embedder.py` | BM25 through FastEmbed (`Qdrant/bm25`); Qdrant applies IDF. |
| `VectorStore` | `vector/qdrant_store.py` | One collection. Dense and BM25 prefetch merged by Reciprocal Rank Fusion. **Every query is filtered by `policy_id`.** Re-indexing a policy replaces its chunks. |
| `CaseRepository` | `db/repositories.py` | PostgreSQL (SQLAlchemy 2). Stores a case with its documents; deleting a case cascades. |
| `ChatRepository` | `db/chat_repository.py` | Questions and answers, in `chat_messages`. Those about a case are deleted with the case. Those outside a case belong to a row in `chat_conversations`. |
| `PlanRepository` | `db/plan_repository.py` | Plan versions, in `plan_versions`. At most one draft and one approved version per plan. |
| `PlanDocumentDownloader` | `web/plan_downloader.py` | Downloads insurers' PDFs. Only the hosts listed in `config/plans/sources.yaml`, also after a redirect; follows robots.txt; limits on size and time. |
| `PageTextReader` | `parsing/pdf_page_text.py` | The plain text of each page of a plan document. |
| `FileStorage` | `storage/local_file_storage.py` | Files under `STORAGE_DIR`, one folder per case. Keys are validated so they cannot leave that folder. |
| `AIService` | `ai/prompted_ai_service.py` | Fills a template from `prompts/`, calls the configured provider, and parses JSON. |
| (provider) | `ai/openrouter_service.py`, `ai/huggingface_service.py`, `ai/groq_service.py` | All use the OpenAI-compatible chat API (`ai/chat_completions.py`): timeouts, and retries with backoff on 429/5xx. Switch with `AI_PROVIDER`. |
| `RuleRepository` | `rules/yaml_rule_repository.py` | Phase 2. |

- **Indexing once per policy.** Every stored chunk carries an `index_version` made from the
  dense model, the sparse model and `CHUNK_MAX_TOKENS`. A policy counts as indexed only for the
  current version, so changing an embedding model or the chunk size means indexing again
  (spec 13.4). Changing to a dense model with a different vector size requires a new
  `QDRANT_COLLECTION`; the store reports this clearly.
- **Models do not hold up the start.** The API starts in seconds. With `DOCLING_PRELOAD=true`,
  Docling (the PDF reader) then loads in the background, about 30 s; an analysis started
  meanwhile waits for it. The embedding models load on first use. The first parse downloads
  Docling's layout, table and OCR models (into the Hugging Face cache). The first embedding
  downloads about 65 MB into `EMBEDDING_CACHE_DIR`.
- **Language model.** Set `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` in `.env`. The API still
  starts without them; only analysis calls fail, with `CONFIGURATION_ERROR`.
  `OPENROUTER_DENY_DATA_COLLECTION=true` sends requests only to providers that do not store or
  train on prompts. Check the chosen model's usage limits and data terms before use.
- **Backup models.** `OPENROUTER_FALLBACK_MODELS` is a JSON list of models that OpenRouter tries,
  in order, when the first one is down or busy. The log event "Language model answered" names the
  model that answered. To stay free, list only `:free` models. All free models of an account share
  one daily limit, so backups do not give more requests. Evaluation runs never use them.
- **Groq.** Set `AI_PROVIDER=groq`, `GROQ_API_KEY` and `GROQ_MODEL`. Its free plan has its own
  limits, also on tokens per minute. Claim analyses fit. Chatbot questions fit 8,000 tokens per
  minute with `CHAT_CONTEXT_MESSAGES=3`, about one plan question a minute. Plan reading is too
  large: set `AI_PROVIDER` to another provider for that one command. `CHAT_AI_PROVIDER` gives the
  chatbot another provider (empty: the same one). Groq's limits are per model, so
  `GROQ_CHAT_MODELS` lists models for the chatbot: the next one takes over at once when one is at its
  limit. Claim analysis always uses `GROQ_MODEL`.
- **Prompts** (`prompts/*.md`) have a `# System` and a `# User` section with `${placeholders}`.
  All templates are validated at start-up. Rendering needs exactly the template's placeholders.
  Untrusted text is fenced as `<<<NAME ... NAME>>>`, and fence markers inside it are defused.
  The model copies, explains and drafts. It never calculates dates or amounts and never decides
  an outcome.
- **Response cache** (`AI_CACHE_ENABLED`) is for development only. It saves request limits by
  reusing identical answers. Settings refuse it in production, because cached answers can hold
  text from claim papers.

## API (Phase 4)

All routes are under `API_PREFIX` (default `/api`); interactive docs at `/api/docs` outside
production. Every error has the same body: `code`, `message`, `requestId`, optional `details`.

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness plus database and vector-store status |
| `GET /policies` | Policies uploaded before, to reuse by `policyId` |
| `GET /plans` | Approved insurance plans with their card details, and the filter choices |
| `GET /plans/{planId}` | One approved plan: details with quote and page, price tables, document links |
| `POST /cases` | Create an empty case (`{"stage": "PRE_CLAIM"}`); pass its id as `caseId` later |
| `GET /cases` | Recent cases (at most `CASES_LIST_LIMIT`) |
| `GET /cases/{caseId}` | One case with its documents and stored report |
| `DELETE /cases/{caseId}` | Delete the case, its records, audit entries and files; the policy index too if no other case uses it |
| `GET /cases/{caseId}/chat` | The case's latest questions and answers (at most `CHAT_LIST_LIMIT`), oldest first, and the longest question allowed |
| `POST /cases/{caseId}/chat` | Ask about the result (`{"question": "..."}`); stores and returns the question with its answer |
| `GET /chat/{conversationId}` | A conversation about plans, by the random code (UUID) kept in the visitor's browser. A new code gives an empty one. |
| `POST /chat/{conversationId}` | Ask about the plans shown (`{"question": "...", "planId": "..."}`; `planId`, optional, is the plan open on the page) |
| `DELETE /chat/{conversationId}` | Delete the conversation |
| `POST /consistency` | Compare names, numbers, dates and amounts across the papers; stores nothing |
| `POST /preclaim` | Pre-claim analysis; creates (or fills) a case and returns it with its report |
| `POST /postclaim` | Post-claim analysis; needs exactly one `REJECTION_LETTER` |

The analysis endpoints take `multipart/form-data`:
- `policy` (PDF) **or** `policyId`;
- `documents` (PDFs) with a matching `documentTypes` list, in the same order;
- `details` (a JSON object);
- optionally `caseId`.

Uploads are PDF only (checked by type and content), at most `UPLOAD_MAX_FILE_BYTES` each and
`UPLOAD_MAX_FILES` per request.

Pre-claim `details`:
- `treatment` (required)
- `plannedDate`
- `estimatedCost`
- `roomRentPerDay`
- `stayDays`
- `preExistingCondition` (true, false or null for unknown)
- `accident`
- `nonDisclosureConcern`

Post-claim `details` (all optional):
- `treatment`: otherwise taken from the papers when they agree;
- `preExistingCondition`;
- `roomRentPerDay`.

### How an analysis works

1. **Policy.** Stored once per content hash and indexed in Qdrant. An existing up-to-date
   index is reused. Every search is filtered to that one policy.
2. **Claim papers.** Stored under `cases/<caseId>/` and parsed with Docling.
3. **Extraction.** The language model copies each value with a page and a quote. Code keeps a
   value only if the quote is on that page and contains the value, then parses it. A fuzzy
   match tolerates OCR noise in words but never a different number. Anything that fails is
   treated as missing.
4. **Policy questions.** Questions such as "is this treatment excluded?" use the clauses
   retrieved for the topic. A "yes" counts only with a quote that is really in a clause. For
   exclusions and the specific-illness list, the model's answer and a code check (is the
   treatment named in the clauses?) must agree; when they disagree, the point stays open. A
   clause that names the treatment because it is covered after a wait or up to a limit is left
   out of the exclusion question. If a waiting period is the reason for a rejection, the claim
   papers (`accident_papers`) are also asked whether the treatment followed an accident.
5. **Rules.** The rules engine decides every outcome, deduction and the result band.
6. **Explanations.** The model explains the most severe findings. An explanation is dropped if
   its quote is not in the clause, it adds a number the finding and clause do not contain, or it
   says what happens to the claim (`explanations.never_say` in `config/analysis.yaml`).
7. **Letter audit (post-claim).** Each statement must be copied from the letter. It is marked
   `SUPPORTED`, `CONTRADICTED` or `CANNOT_VERIFY` from the rules engine's findings for its
   basis. The clause shown is the rule the insurer refers to, also if the insurer applied it
   wrongly. A grievance draft is written only for `GROUNDS_TO_CHALLENGE` and is checked the same
   way.
8. **Storage.** The case, report, findings, extracted fields and an audit trail are stored. The
   audit trail holds identifiers, codes and counts only.

### Questions about a result

The site has one chatbot, opened with the button at the bottom right of every page. On a result page
it answers about that result, and about the insurance plans shown on the site (see
[Questions about plans](#questions-about-plans)). For each question:

1. **What the model sees.** The case's stored report and form details, clauses found in **this
   case's policy only**, and the last `CHAT_CONTEXT_MESSAGES` messages. The policy is searched
   twice: with the question alone, and with the treatment, the insurer's reason and the previous
   question added, so questions such as "why?" or "is that correct?" find the right clause.
2. **What it returns.** The kind of question, an answer, and the report items and clauses the
   answer relies on.
3. **What code checks.** Every cited item must exist, every policy citation needs a quote that is
   really in that clause, and every number must be in the case data or those clauses. A number that
   appears only in the user's question does not count. An answer that fails goes back
   to the model once with the reason. If it fails again it is not shown, and the model is asked for
   a last reply that says what it could not confirm. Only if that fails too is the outcome
   `NOT_CONFIRMED`. Codes, ISO dates and raw amounts in a checked answer are then put in plain words.
   Where the documents leave something open, the model may add a paragraph starting "In general,"
   from its general knowledge. Code cuts its sentences that have a number, a plan, a judgement or a
   promise.
4. **What is stored.** The question, outcome, answer and sources, in `chat_messages`. If the
   language model fails, nothing is stored and the question can be sent again. Logs hold outcomes
   and counts only.

| Outcome | Meaning |
|---|---|
| `ANSWERED` | An answer from the documents, with its sources |
| `NOT_IN_CASE` | The case and policy do not answer it |
| `NEW_ANALYSIS_NEEDED` | "What if" with another date, amount, treatment or document |
| `ADVICE` | Medical or legal advice, or a prediction of the insurer's decision |
| `SMALL_TALK` | A greeting, thanks, a complaint or a question about the assistant |
| `EXPLAINED` | Any question about insurance in general, also other kinds of insurance; no numbers, no plan named, and marked as a general explanation |
| `OFF_TOPIC` | Nothing to do with insurance; the reply says why it cannot help and what to ask instead |
| `UNCLEAR` | Cannot be understood; the reply asks what is meant |
| `UNSAFE` | Asks for something dishonest, harmful or abusive, or for the instructions; refused, with the honest way named |
| `URGENT` | Someone may be in danger; the reply gives a number from `urgent_help`, and code cuts its sentences about plans or cover |
| `NOT_CONFIRMED` | The answer failed the checks |
| `NOT_IN_PLANS` | The insurers' documents do not answer it |
| `ASK_NEEDS` | A question about the visitor's needs, before plans are suggested (in `advice`) |
| `SUGGESTED` | The plans that fit, with prices and reasons (in `advice`) |
| `NO_PLAN_FITS` | No plan fits; `advice` says what left out the most plans |
| `PLAN_CHOICE` | A plan was asked for, but every question about the needs was skipped |
| `NEEDS_CLAIM` | About the visitor's own claim, asked outside a result page |
| `NO_PLANS` | No plan has been approved yet; the language model is not called |
| `GREETING`, `GREETING_NO_PLANS`, `GREETING_CLAIM`, `PLAN_LIST` | Only in older messages, from before the AI worded every reply |

The AI words every reply, also greetings and "I did not find that". A reply without sources is
checked by its kind: code checks that it has no number that is not in the evidence and none of the
words in `never_say` and `never_promise` (`config/plans/chat.yaml`). Harmless phrases such as "best to
confirm" are listed in `never_say_except`. Fixed texts remain for errors,
`NO_PLANS`, `NOT_CONFIRMED` and the steps of a plan suggestion.

The chat explains a result and never changes it. Limits:
- The full text of the bill, discharge summary and letter is not stored, so only the values and
  statements in the report can be asked about.
- The checks cover citations, quotes and numbers. They cannot prove that every sentence is a correct
  reading of its source, so the sources are shown with each answer.

`config/analysis.yaml` holds the business content: which fields to read per document type,
retrieval queries, question wording, document checklists, alerts, missing-evidence items and
next steps. It is validated at startup. Its guidance texts are a first draft marked
`TODO(review)`.

Known limitations:
- Renewal breaks, porting and non-payable bill lines are not read from the papers.
- The sum insured is taken as fully available, because earlier claims in the year are unknown.
- Fraud is not detected.
- A treatment written differently from the policy's wording ("cataract" vs "cataract
  surgery") leaves the point open rather than matched.

## Insurance plans

The home page lists health insurance plans, read from the free, public PDF documents on
insurers' own sites. There is no free official service for this data, and comparison sites are
not used. The site shows no plan until one has been approved.

| Step | Command (`make plans-... PLAN=<id>` works too) | What it does |
|---|---|---|
| 1 | `./tasks.ps1 plans-refresh [<id> ...]` | Downloads the documents and reads changed ones into a draft. Without an id: all plans. |
| 2 | `./tasks.ps1 plans-review [<id> ...]` | Shows each draft: values, pages, price tables and problems found. |
| 3 | `./tasks.ps1 plans-approve <id> -StillSold` | Shows the draft to visitors. Use `-StillSold` (`SOLD=yes` with make) only after checking that the insurer still sells the plan. |
| - | `./tasks.ps1 plans-restore <id>` | Goes back to the earlier approved version. |

- **Details** (cover, waiting periods, exclusions, joining rules) are copied out by the AI with
  the exact quote and page. The plan page shows the insurer's sentence below each value, because the
  checks cannot tell whether a condition was left out. Read both when you review a draft. Code keeps a value only if the quote is really on that page. Anything
  not found is shown as "Not found in the document".
- **Prices** are read by code only, never by the AI. A plan whose insurer publishes no price
  table that can be read shows "Price not available here". A table that does not say whether GST is
  included (`gst_included: null`) is shown with that note.
- Step 1 needs a working AI key. If the key or the free limit runs out, the run stops, and running
  it again continues with the plans still to be read.
- Which plans, documents, details, filters and example price are used is set in `config/plans/`.
  To add a plan, follow the notes at the top of `sources.yaml`.
- A plan not checked for `stale_after_days` is marked "May be out of date".
- Plans are listed by insurer name and are not ranked. Before making the site public, check
  whether IRDAI's rules for insurance comparison sites apply to it.

### Questions about plans

Outside a result page the chatbot answers only about the approved plans.

1. **Code decides which plans a question is about:** those it names, else the one open on the page,
   else those discussed before. A comparison (`compare_words`) that names one plan also uses the open
   one or the one before. At most `plans_per_question` plans are sent with everything read about them.
   "Any other insurance plan?" or "look into others" (`other_plans`) looks at every plan, also with
   one plan open: at the detail asked for, else the one asked for before, else those on the cards.
2. **What the model sees.** The names of all plans; the approved details and prices of the plans in
   question and passages from their documents; and the last `CHAT_CONTEXT_MESSAGES` messages. A
   question about prices, or about some details of several plans, gets only what it asks about. So
   does a question about plans in general, for every plan (`detail_words` and `price_words`). For
   other things people ask about, such as ambulance or dental treatment (`search_topics`), the
   documents of every plan are searched, and the model is told in which nothing was found. If no age is given, the example age is used for prices.
3. **What code checks.** Every citation must exist, every quoted passage must contain the quote, every
   number must come from a cited plan, and an answer about several plans must name each of them. A
   list that leaves out plans, and "not found" although a passage has words of the question, are
   questioned once, and shown if the model then has nothing better. Words listed under `never_say` (such as "best" or "guaranteed") are refused. One correction is allowed.
4. **Sources** are shown with the insurer, document and page, and link to the insurer's PDF.

Names people use for plans and insurers, limits and refused words are in `config/plans/chat.yaml`.

### Plan suggestions

"Which plan should I take?" starts up to three short questions (who it is for and ages; cover and
budget; an existing illness, yes or no, and preferences). Each is asked once and can be skipped.

1. **The AI only reads the visitor's words.** Code accepts an age, cover or budget only if it is written
   in the message.
2. **Code chooses the plans.** Plans that cannot fit the ages, cover amount or family are left out. The
   others are ordered by points for budget, waiting period and preferences; equal plans are listed by
   insurer name. At most `most_suggested` plans are shown.
3. **Reasons** come from these rules, with the insurer's own words and page. The AI does not write them.
   A detail not found in the documents is shown as "Not checked" and never leaves a plan out.
4. **Prices** come from the insurer's table for the ages told. A family price is shown only where the
   insurer prints the rule for it (`family_prices`), and only for the exact document it was read from.

Questions, points and preferences are in `config/plans/suggestions.yaml`. They were made for
this project and approved by its owner on 2026-12-25; they are not an official standard. On a result page nothing is taken from the claim: only what the
visitor types is used.

**Privacy.** Conversations about plans have no account: whoever has the random code can read them. The
code is masked in the logs. "Clear chat" deletes a conversation. One unused for
`CHAT_CONVERSATION_KEEP_DAYS` is no longer shown, and is deleted the next time anyone asks a question.
With `AI_CACHE_ENABLED` (development only), copies of answers also stay in the response cache.

## Frontend (Phase 5)

Open the frontend at `http://localhost:<FRONTEND_PORT>` once `make run` / `./tasks.ps1 run`
is up. A fixed banner on every screen says not to delay urgent treatment.

| Route | Screen |
|---|---|
| `/` | Home: disclaimer, the Pre-claim and Post-claim cards, insurance plans (search and filters), and the Saved cases table (open, delete). Nothing is uploaded here. |
| `/plans/:planId` | One insurance plan: every detail with a link to its page in the insurer's document, and the insurer's price tables. |
| `/preclaim` | Pre-claim upload and details: the policy (upload, or choose one indexed before), the treatment details, and the claim papers with their document types. |
| `/preclaim/consistency` | Consistency check: field, Document A, Document B and status for the papers. Nothing is saved. |
| `/postclaim` | Post-claim upload: the rejection letter, the policy, the claim papers and optional details. |
| `/cases/:caseId` | The result for a saved case: the pre-claim result (summary tiles, alerts, findings with pages, documents checklist, consistency) or the post-claim result (result, insurer's reason, plain-words explanation, letter audit, next steps, draft grievance letter). Both show the policy ID and page count, unverified rules, and the disclaimer. |

Every page has the button that opens the chatbot. Plan cards also have "Ask about it".

Conventions:
- All user-facing text is in `frontend/src/strings/index.ts`, including the wording for each
  reason code and enum value. The compiler checks that every backend code has a label.
- All API paths are in `frontend/src/api/endpoints.ts`, and all requests go through
  `frontend/src/api/client.ts`. The types in `frontend/src/types/api.ts` mirror the backend
  schemas.
- Colours, spacing and sizes come from `frontend/src/app/theme.css`.
- Every screen has loading, empty and error states. Error messages come from the backend
  error code: unreadable files, missing details, an unavailable service, rate limits, the daily AI
  limit with the time it ends (`AI_DAILY_LIMIT_REACHED`, HTTP 429 with `retryAt`), and the
  AI provider account running out of credit (`AI_CREDITS_EXHAUSTED`, HTTP 503).
- The form checks in the browser are only hints. The server validates everything again.

## Rules engine (code decides, AI explains)

Dates, waiting periods, limits, deductions, field matching and result bands are all calculated
in `backend/app/domain/rules/`. The language model never decides any of them.

```
ClaimContext (facts, each with a policy page or document page)
  -> RulesEngine runs the rule groups in order:
       1 PolicyStatusCheck      treatment date within an active period; renewal breaks, porting
       2 WaitingPeriodCheck     initial / specific illness / pre-existing disease (+ regulatory caps)
       3 MoratoriumCheck        only when non-disclosure is in question
       4 ExclusionsLimitsCheck  exclusions; then deductions in a fixed order -> payable estimate
       6 CrossDocumentCheck     names, dates, amounts, stay length, dates vs. policy period
     each producing Findings: outcome + reason code + sources + rules applied (+ deduction)
  -> 5 result rules: pre-claim band, or post-claim result
```

Rule group numbers follow the project document (section 8.9); the result rules (5) run last.

- **Outcomes** (from the policyholder's point of view): `SATISFIED`, `BLOCKING`,
  `OPEN_CONDITION`, `MISSING_INFORMATION`, `NOT_ASSESSABLE`, `NOT_APPLICABLE`.
- **Pre-claim band:** a blocking clause gives `UNLIKELY`; otherwise missing information gives
  `CANNOT_ESTIMATE`; otherwise an open condition gives `UNCERTAIN`; otherwise `LIKELY`. If nothing
  could be assessed, the result is `CANNOT_ESTIMATE`.
- **Post-claim result:** if the cited clause can't be found, `CANNOT_ASSESS`; a contradicted
  statement or a basis the rules disprove gives `GROUNDS_TO_CHALLENGE`; a basis the rules confirm
  gives `APPEARS_JUSTIFIED`; anything else gives `CANNOT_ASSESS`.
- **Accidents:** if the policy lifts a waiting period for accidents (confirmed by a quote) and a
  claim paper shows the accident, a rejection for that period gives `GROUNDS_TO_CHALLENGE`. If the
  policy does not say so, an initial waiting period stays open and a listed illness keeps its wait.
- **Guarantees, enforced by the `Finding` type:** a `SATISFIED`, `BLOCKING` or `OPEN_CONDITION`
  finding must cite a source, otherwise it is marked `NOT_ASSESSABLE`. A `SATISFIED` or
  `BLOCKING` finding can never rely on a rule that is not verified for the case.
- **Regulatory values** live in `config/rules/*.yaml`; all are currently unverified.
  See [config/rules/README.md](config/rules/README.md) for the format, how to verify a rule,
  and how unverified rules are handled.

Documented assumptions (pending confirmation):
- A waiting period is complete on the day its length, counted from the continuous-cover start,
  has passed. Month arithmetic clamps to the month end.
- Deductions are applied in this order: non-payable items, room-rent excess, sub-limit,
  co-payment, remaining sum insured. The payable figure is always an estimate.
- A stated length of stay matches if it equals either the number of nights or the inclusive
  number of days.

## Evaluation

The evaluation set is in `backend/tests/evaluation/`. Everything in it is synthetic: three
invented policies and 20 hand-labelled cases (10 pre-claim, 10 post-claim) in `cases.yaml`.
The PDFs are generated from that file, and every page is marked SYNTHETIC.
Each case has the expected result, the coverage/waiting-period/limit findings that must appear,
the letter-audit status (post-claim), and the policy pages a search must find. Six errors are
planted across four cases (a wrong policy number, patient name, amount or date on one paper).
`PRE-01` checks the other direction: "Mrs. Asha Verma" against "Asha Verma" must not be flagged.

Run from `backend/` (reports go to `data/evaluation/`, which is git-ignored):

```bash
uv run python -m tests.evaluation.runner system                    # full system, hybrid search
uv run python -m tests.evaluation.runner system --retrieval dense  # full system, dense-only
uv run python -m tests.evaluation.runner retrieval                 # dense-only vs hybrid search
uv run python -m tests.evaluation.runner baseline                  # score chat-app answers
uv run python -m tests.evaluation.runner export ../data/chat-app   # files for the chat app
```

- Add `--cases PRE-01,POST-02` to run a subset.
- `system` needs the language model configured in `.env`. Without it, the run stops with exit
  code 2 before anything is created. It analyses each case through the same services as the API.
  At the end it deletes the cases it created, and their policy indexes unless a saved case uses
  them.
- `retrieval` needs no language model. It indexes the three policies, runs each labelled search
  in both modes, and reports hit rate and mean reciprocal rank in the top `RETRIEVAL_TOP_K`.
- Each report (`.md` and `.json`) lists the expected and actual result for every case, then the
  totals against the targets.

| Metric (project document, section 21) | Target |
|---|---|
| Results that match the hand label | at least 90% |
| Planted errors found | at least 90%, few false alarms |
| Blocking clauses rated as likely approval | none |
| Findings without a source (unless marked not assessed) | none |
| Compared with a general AI chat app | better |

**Chat-app baseline (manual).** Nothing is sent to a chat app automatically.
1. Run `export`. It writes one folder per case: the policy, the claim papers and
   `question.txt`.
2. Give each folder to the chat app in a fresh conversation.
3. Enter its answers in `backend/tests/evaluation/baseline_chat_app.yaml`: the tool, model and
   date, then for each case the result code, the planted fields it named, and notes.
4. Run `baseline`, or `system`, which then shows both side by side.

Use only the synthetic files with a chat app.

**Known gaps the set is built to show.** These are labelled with the correct answer, so they
count as misses:
- `POST-04`: septoplasty rejected as "cosmetic". The policy excludes cosmetic surgery, and the
  system has no medical knowledge to tell the two apart.

The rule values the labels touch (waiting-period caps, moratorium) are `verified: false` in
`config/rules`. The synthetic policies stay within them, so no label depends on an unverified
value.

## Notes

- Integration tests (`pytest -m integration`) need the Docker services running. If a service is
  unreachable they fail with a clear message rather than skipping. The parser, embedding and
  retrieval tests use synthetic PDFs generated in `backend/tests/fixtures/synthetic_pdfs.py`.
  The first run downloads the models, so it needs internet and takes a few minutes.
- Keep `QDRANT_IMAGE_TAG` within one minor version of the installed `qdrant-client`. An
  integration test checks this.
- On Windows without Developer Mode, Hugging Face caches models by copying rather than symlinking.
  It works but uses more disk. The test configuration ignores only that warning.
- The frontend npm scripts call tools through `node ./node_modules/...`, because Windows
  `.cmd` shims break when the project path contains `&`.
- Starlette's `TestClient` prefers `httpx2` but supports `httpx`, which this project already
  uses. The test configuration ignores only that exact deprecation message. If a future
  Starlette drops `httpx` support, the import fails loudly rather than silently.
