# Prompt 2 — dhar: Hindsight memory engineer

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own Hindsight persistence and retrieval.

## Owned files
- `services/memory.py`
- `tests/test_memory.py`
- `docs/MEMORY_NOTES.md`

## Tasks
1. Check the installed `hindsight-client` version and use its matching official Python SDK/API signatures. Do not invent method names or copy an old SDK example without checking it.
2. Build a minimal client from environment variables; fail safely when credentials are missing.
3. Implement `retain_meeting(deal_id, meeting_id, approved_meeting)` using the deal's trusted memory-bank mapping.
4. Implement `recall_deal(deal_id, query, max_tokens=1200)` and return normalized evidence objects for the workflow and UI.
5. Use stable deal and meeting identifiers in metadata where supported.
6. Retain approved facts only. Preserve evidence and confirmed/inferred status.
7. Handle duplicate retain attempts safely and document the strategy. If the SDK/API supports idempotency, use it; otherwise detect the existing meeting event in app storage before retry.
8. Do not let caller-supplied bank IDs choose the target bank. Resolve bank mapping from the trusted deal record through a parameter/service contract agreed with Pranay/Karthikeya.
9. Add tests using mocks; add a documented manual cloud smoke test.
10. Explain how memory bank mapping, Recall filters, token limits and failure states work.

## Non-goals
- Do not implement the LLM prompts or dashboard.
- Do not use Hindsight as the deal/ticket database.
- Do not call Reflect on every operation; recommend it only for a clear use case.

## Acceptance tests
- Retain a confirmed meeting for Deal A.
- Recall a fact from that meeting in a later request.
- Deal B does not retrieve Deal A's memories through the app interface.
- Missing Hindsight credentials return a clear configuration error without exposing secrets.
- A failed Retain is reported as pending/failed, never as success.

## Delivery
Commit on `feat/memory-dhar`, run tests, push and open a PR.
