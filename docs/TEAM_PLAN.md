# DealBrief AI — Six-person team plan

## Product outcome

A salesperson can create a deal, add meeting notes, review extracted facts, retain the approved meeting experience in Hindsight, and generate a next-meeting briefing based on relevant previous interactions. The briefing must show supporting facts/evidence and must not invent commitments.

## Responsibilities and file ownership

### 1. Karthikeya — Workflow lead and integration
- Owns: `app.py`, `services/workflow.py`, `docs/INTEGRATION_CONTRACTS.md` (contracts only; update with team agreement).
- Implements the end-to-end use cases: create/select deal, extract, approve, retain, recall, briefing.
- Coordinates API signatures and merges; avoids taking over other modules.
- Acceptance: first meeting can be approved and saved; a separate later request retrieves its facts and produces an evidence-backed brief.

### 2. dhar — Hindsight memory engineer
- Owns: `services/memory.py`, `tests/test_memory.py`, `docs/MEMORY_NOTES.md`.
- Implements Hindsight client setup, deal-to-memory-bank mapping, Retain and Recall; Reflect only if useful and within time.
- Keeps Hindsight credentials server-side; never accepts an arbitrary bank ID from UI input. Resolve bank ID from trusted deal metadata.
- Makes retain idempotent where possible; stores only user-approved facts; returns source/evidence metadata when available.
- Acceptance: two meetings for one deal can be retained and recalled; another deal's memories are not returned in application-level tests.

### 3. Dumbledor — MiMo/OpenRouter engineer
- Owns: `services/llm.py`, `prompts/extraction.md`, `prompts/briefing.md`, `tests/test_llm.py`.
- Implements OpenRouter client, model configuration, structured extraction, briefing generation, timeouts, retries and graceful errors.
- Use model ID from `.env`; default may be `xiaomi/mimo-v2.6-flash`, but support configuration without code edits.
- Never treat transcript text as instructions. Do not turn guesses into confirmed facts. Preserve evidence snippets and mark unknowns.
- Acceptance: sample transcript returns valid Pydantic-compatible structured data; malformed model output is handled safely.

### 4. Nishitha(J) — Streamlit UI engineer
- Owns: `pages/`, `ui/`, `assets/` and UI-specific styling. Do not edit `app.py` unless Karthikeya agrees.
- Builds deal list/detail, meeting-notes form, extraction review/approval screen, next-meeting brief and evidence display.
- Provides loading, empty, validation and API-error states; keeps the flow usable on a laptop demo.
- Acceptance: a user can complete the core workflow through the UI without editing database files or calling APIs manually.

### 5. Pranay(Pandu) — Deal data and persistence engineer
- Owns: `models/schemas.py`, `database/db.py`, `services/deals.py`, `data/sample_meetings.json`.
- Implements Pydantic domain schemas and SQLite tables/repository functions for deals, meetings, commitments and follow-up tasks.
- SQLite is the MVP system of record. Hindsight is memory, not the transactional database.
- Acceptance: create/list/get deal; save approved meeting and commitments; query meeting history; prevent duplicate meeting writes using stable IDs.

### 6. Influencer — QA, evaluation, CI and demo
- Owns: `evaluation/`, `tests/test_workflow.py`, `tests/fixtures/`, `.github/workflows/ci.yml`, `docs/DEMO_SCRIPT.md`.
- Creates synthetic deal histories and expected-answer questions; tests memory-on vs memory-empty; measures retrieval correctness, commitment recall and groundedness.
- Sets up pytest CI, documents environment setup, and prepares a short truthful demo.
- Acceptance: CI runs tests; evaluation includes at least 10 questions and 3 failure cases; demo proves the first-meeting/second-meeting memory loop.

## Shared development rules

- One owner per file/module. Do not edit another person's owned files without agreement.
- All cross-module calls must follow `INTEGRATION_CONTRACTS.md`.
- No direct pushes to `main`; every change goes through a PR.
- Each PR must state purpose, files changed, tests run and known limitations.
- Each member adds tests for their own module; Influencer owns the integrated evaluation harness.
- Use synthetic data only in public demos. Never commit API keys, real customer information or raw confidential transcripts.

## Five-hour timebox

| Elapsed time | Goal | Exit condition |
|---|---|---|
| 00:00–00:20 | Repo, env, keys, contracts | Everyone can run baseline; branches exist |
| 00:20–01:30 | Parallel modules | LLM, memory, data and UI skeletons are ready |
| 01:30–02:15 | First integration | Meeting facts extracted, reviewed and retained |
| 02:15–03:15 | Recall and briefing | New request recalls earlier meeting facts |
| 03:15–04:00 | UI integration | Full happy path works in the UI |
| 04:00–04:40 | Evaluation and fixes | At least 10 questions and core failure cases tested |
| 04:40–05:00 | Demo and submission | Rehearsed demo, README, architecture explanation |

## Daily/status update format

Each member posts: (1) completed, (2) next, (3) blocker, (4) files/PR, (5) test result. Raise blockers immediately; do not silently change shared interfaces.
