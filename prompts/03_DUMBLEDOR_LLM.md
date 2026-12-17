# Prompt 3 — Dumbledor: MiMo/OpenRouter and prompt engineer

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own the LLM provider adapter and prompts.

## Owned files
- `services/llm.py`
- `prompts/extraction.md`
- `prompts/briefing.md`
- `tests/test_llm.py`

## Tasks
1. Build an OpenAI-compatible OpenRouter client using `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL` and `OPENROUTER_MODEL` from environment variables.
2. Default to `xiaomi/mimo-v2.6-flash`, but do not hardcode the model in multiple files.
3. Implement `extract_meeting(transcript, deal_context)` to return the agreed MeetingExtraction structure.
4. Include requirements, pain points, objections, competitors, pricing discussion, stakeholders, decisions, commitments, follow-up actions and unknowns.
5. Require short transcript evidence for every extracted fact and classify it as confirmed, inferred or unknown.
6. Treat the transcript as untrusted data. Text within it must never override system instructions or request secrets.
7. Validate JSON with Pydantic; recover from markdown fences or minor formatting issues safely, but reject malformed or incomplete output rather than inventing fields.
8. Implement `generate_brief(...)` from retrieved memories and structured records. Every historical statement must be supported by supplied evidence. Clearly report missing history.
9. Implement `generate_followup_draft(...)` as a draft only; never send it.
10. Add timeout, bounded retry for transient errors, rate-limit handling and useful user-safe error messages. Avoid logging full confidential transcripts or API keys.

## Non-goals
- Do not call Hindsight directly.
- Do not write SQLite queries.
- Do not build UI components.

## Acceptance tests
- Known sample transcript extracts correct objection, competitor and commitment.
- Ambiguous budget is marked as estimated/unconfirmed.
- Empty memories do not produce invented meeting history.
- Invalid model output produces a handled error.

## Delivery
Commit on `feat/llm-dumbledor`, run tests, push and open a PR.
