# DealBrief AI — Test & Quality Plan

## 1. Test Pyramid

| Layer | File | Mode | What it verifies |
|---|---|---|---|
| **Unit** | `tests/test_unit_components.py` | Offline (mocked SDKs) | Pydantic schemas, LLM JSON/fenced-JSON parsing & malformed JSON errors, Hindsight bank derivation & `RecallResponse` normalization, SQLite CRUD & foreign keys, workflow ordering (`extract` does not retain) |
| **UI Helpers** | `tests/test_ui_helpers.py` | Offline (pure Python) | Input validation, status normalization (`confirmed`/`inferred`/`unknown`/`contradicted`), commitment aggregation, error/secret sanitization, follow-up draft grounding, zero direct DB/provider imports in UI |
| **UI Integration** | `tests/test_ui_app.py` | Offline (`AppTest`) | No-deal empty state, deal creation & no-meetings workspace, extraction failure error handling, approval gate before Retain, `partial_success` memory failure recovery, empty-memory briefing & follow-up draft |
| **Workflow** | `tests/test_workflow.py` | Offline (mocked LLM/Hindsight) | Unknown deal rejection, empty transcript rejection, DB-before-Retain, failed Retain preserving DB record, duplicate `meeting_id` idempotency, deal-scoped Recall |
| **Security & Reliability** | `tests/test_security_reliability.py` | Offline | `.gitignore` ignores `.env`/`*.db`, no real API keys in tracked files, cross-deal memory isolation, prompt injection treated as data, Hindsight outage resilience, duplicate Retain guard, LLM timeout handling |
| **E2E Acceptance** | `tests/test_e2e_acceptance.py` | Offline fake + optional live | 8-step Acme Systems scenario (extract -> approve/retain -> briefing with evidence -> second deal isolation), plus optional `RUN_LIVE_INTEGRATION=1` smoke test |
| **Memory Evaluation** | `tests/test_evaluation_harness.py`, `evaluation/run_eval.py` | Offline deterministic | 22-case synthetic benchmark across 5 deals measuring retrieval hit rate, commitment recall accuracy, groundedness, cross-deal leakage, and empty-memory honesty |

## 2. Offline Mocked vs. Live Integration Tests

- **Default CI & Local (`pytest -v`)**: Runs 100% offline with deterministic mocks/fakes. Requires **no** real `OPENROUTER_API_KEY` or `HINDSIGHT_API_KEY`.
- **Optional Live Smoke Test**: Guarded by `RUN_LIVE_INTEGRATION=1`:
  ```bash
  export RUN_LIVE_INTEGRATION=1
  export OPENROUTER_API_KEY="your-key"
  pytest tests/test_e2e_acceptance.py -v
  ```

## 3. Security & Reliability Checklist

- [x] `.env` and `*.db` are listed in `.gitignore`
- [x] No real API keys appear in tracked files
- [x] Prompt injection in transcripts is treated as untrusted data and never triggers Retain
- [x] One deal cannot retrieve another deal's memory (`deal-bank-{deal_id}`)
- [x] Invalid deal IDs are rejected before LLM/Hindsight calls
- [x] Hindsight outage preserves the approved meeting in SQLite with `memory_status="failed"`
- [x] LLM timeouts and malformed JSON return safe, user-readable errors
- [x] Duplicate Retain calls are guarded by `meeting_id` idempotency
