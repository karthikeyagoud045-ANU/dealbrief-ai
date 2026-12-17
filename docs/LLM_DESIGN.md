# DealBrief AI — LLM Integration & Prompt Design (`Dumbledor`)

## 1. Overview

`services/llm_openrouter.py` provides a provider-isolated, schema-validated LLM adapter for DealBrief AI using **Xiaomi MiMo-V2.6-Flash** (`xiaomi/mimo-v2.6-flash`) via **OpenRouter** (`https://openrouter.ai/api/v1`). `services/llm.py` re-exports its typed service and keeps the original dict-based UI API compatible.

Primary responsibilities:
- `extract_meeting(transcript, deal_context=None) -> MeetingExtraction`
- `generate_brief(...) -> MeetingBrief` (supports both `(deal, memories, meetings)` and `INTEGRATION_CONTRACTS.md` `(deal, current_context, memories, pending_commitments)`)
- `generate_followup_draft(deal, meeting, brief=None, tone="professional") -> FollowupDraft` (P1, draft-only)

Non-responsibilities (strictly isolated):
- No Hindsight SDK calls (`services/memory.py`)
- No SQLite persistence (`services/deals.py`, `database/db.py`)
- No Streamlit UI rendering (`app.py`, `pages/`, `ui/`)

---

## 2. OpenRouter & Xiaomi MiMo-V2.6-Flash Verification

Verified OpenRouter model capabilities for `xiaomi/mimo-v2.6-flash`:
- **Base URL:** `https://openrouter.ai/api/v1` (OpenAI-compatible `POST /chat/completions`)
- **Model ID:** `xiaomi/mimo-v2.6-flash` (configurable via `OPENROUTER_MODEL`)
- **Context / Output:** 1M+ token context window and up to 131,072 output tokens (bounded aggressively in DealBrief AI to keep latency and cost predictable).
- **Structured Outputs (`response_format`):** Supports `json_schema` (strict JSON schema mode) and `json_object`, plus OpenRouter `reasoning` controls.
- **Multi-provider variance handling:** Because OpenRouter routes across multiple underlying providers whose `response_format` support can differ, `OpenRouterClient` sends `json_schema` first and automatically falls back (`json_schema` → `json_object` → unconstrained JSON prompt) if a provider/custom model returns HTTP 400/404/422 indicating `response_format` or `json_schema` is unsupported.
- **Think-tag / fence resilience:** `_strip_reasoning_and_fences()` strips optional `<think>...</think>` blocks and markdown code fences before `json.loads()` and Pydantic validation.

---

## 3. Configuration & Secret Management

All settings are loaded from environment variables via `LLMConfig.from_env()`:

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | *(required)* | Bearer token; never hardcoded, logged, or echoed in errors/`repr` |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter API base URL |
| `OPENROUTER_MODEL` | `xiaomi/mimo-v2.6-flash` | Configurable OpenRouter model identifier |
| `OPENROUTER_TIMEOUT_SECONDS` | `45.0` | Explicit connect/read/write/pool timeout |
| `OPENROUTER_MAX_RETRIES` | `2` | Bounded retries for 429, 5xx, timeouts, empty responses |
| `OPENROUTER_EXTRACTION_MAX_TOKENS` | `2500` | Bounded extraction output tokens |
| `OPENROUTER_BRIEFING_MAX_TOKENS` | `2200` | Bounded briefing output tokens |
| `OPENROUTER_FOLLOWUP_MAX_TOKENS` | `1200` | Bounded follow-up draft output tokens |
| `OPENROUTER_REPAIR_MAX_TOKENS` | `2500` | Bounded single JSON repair output tokens |
| `OPENROUTER_EXTRACTION_TEMPERATURE` | `0.1` | Low temperature for deterministic extraction |
| `OPENROUTER_BRIEFING_TEMPERATURE` | `0.2` | Low temperature for grounded synthesis |
| `OPENROUTER_FOLLOWUP_TEMPERATURE` | `0.3` | Controlled temperature for draft emails |
| `OPENROUTER_MAX_INPUT_CHARS` | `120000` | Upper input size guardrail |
| `OPENROUTER_USE_JSON_SCHEMA` | `true` | Enables `response_format.type = "json_schema"` |
| `OPENROUTER_REQUIRE_PARAMETERS` | `false` | Optional `provider.require_parameters` toggle |
| `OPENROUTER_REASONING_EFFORT` | *(unset)* | Optional OpenRouter `reasoning.effort` override |

Missing or blank `OPENROUTER_API_KEY` raises `LLMConfigurationError` before any network call.

---

## 4. Prompt Engineering & Security Isolation

Prompt templates live in versioned Markdown files:
- `prompts/extraction.md`
- `prompts/briefing.md`
- `prompts/followup.md`

### Key safeguards
1. **Prompt-injection isolation:** Transcripts and retrieved records are wrapped in explicit XML-style data delimiters (`<untrusted_transcript>`, `<authorized_deal_context>`, `<retrieved_memories>`, `<meeting_history>`, `<pending_commitments>`). Closing tags inside untrusted text are escaped (`&lt;/untrusted_transcript&gt;`) so embedded injection strings cannot break out of the data block.
2. **Uncertainty preservation:**
   - Fact statuses support `confirmed`, `inferred`, `unconfirmed`, `contradicted`, and `unknown`.
   - Hedged numbers (`"around five lakh"`) map to `unconfirmed`; hedged commitments (`"we may send a document"`) go to `follow_up_actions` with `certainty="unconfirmed"` and `status="unknown"` rather than confirmed `commitments`.
   - Synonyms such as `"tentative"` or `"estimated"` normalize to `"unconfirmed"`, never `"confirmed"`.
3. **Briefing grounding & conflict surfacing:**
   - Empty memory + empty meeting history deterministically enforces `has_prior_history = False` and `"Not recorded"` summary without inventing history.
   - Conflicting memories are captured in `conflicts: list[MemoryConflict]` citing both statements and both sources.
   - Strategy suggestions (`suggested_agenda`, `questions_to_ask`) carry `label = "recommendation"`.
4. **Follow-up safety:** `FollowupDraft.draft_only` is always enforced as `True`; the service never sends emails.

---

## 5. Output Validation, Bounded Repair, and Error Handling

1. **Primary parse & Pydantic validation:** Response text is cleaned (`<think>` removal, fence stripping, JSON brace extraction), parsed with `json.loads`, and validated with Pydantic v2 (`model_validate`).
2. **Single bounded repair attempt:** If `json.loads` or Pydantic validation fails, `LLMService._repair_json` makes **at most 1** repair call (`temperature=0.0`, `response_format={"type": "json_object"}`) passing only the malformed output and concise validation error.
3. **No unvalidated pass-through:** If the repair attempt fails, `LLMValidationError` is raised. Unvalidated raw LLM text is never returned as trusted structured data.
4. **Typed exceptions:**
   - `LLMConfigurationError` (missing key / missing prompt / invalid env config)
   - `LLMAuthenticationError` (401/403, non-retryable)
   - `LLMRateLimitError` (429 after bounded retries respecting `Retry-After`)
   - `LLMTimeoutError` (`httpx.TimeoutException` / 408 after retries)
   - `LLMProviderError` (402, 404, 5xx, network errors, or HTTP 200 OpenRouter `{"error": ...}` envelopes)
   - `LLMEmptyResponseError` (missing choices or empty content)
   - `LLMValidationError` (invalid input type/size, or invalid JSON/schema after repair)

---

## 6. Evaluation Coverage & Scoring Notes

`tests/test_llm.py` includes 11 structured evaluation scenarios (10 required + P1 follow-up/contract check) plus 19 client/error/validation unit tests, all using mocked OpenRouter HTTP transports and duck-typed OpenAI clients:
1. Explicit budget (`$85,000` confirmed) vs tentative budget (`around five lakh` unconfirmed).
2. Explicit promise (`confirmed` commitment) vs suggestion (`unconfirmed` follow-up).
3. Competitor mention (`AcmeCRM`) vs unrelated tools (`Slack`, `Excel`).
4. Multiple stakeholders with roles and verbatim quotes.
5. Contradictory notes (`status="contradicted"`) & conflicting memories (`conflicts` citing both sources).
6. Missing due date (`due_date=None`, flagged in `unknowns`, named owner preserved in `owner_name`).
7. Unresolved objection preserved in `known_objections` with recommendations labeled.
8. Prompt-injection text inside transcript (`</untrusted_transcript>` escaped, zero secret leakage).
9. Empty transcript (zero API calls, zero hallucinated facts) & very short transcript.
10. No historical memories (`has_prior_history=False`, `"Not recorded"` summary).
11. P1 `generate_followup_draft` (`draft_only=True`) and `INTEGRATION_CONTRACTS.md` 4-arg `generate_brief` compatibility.
