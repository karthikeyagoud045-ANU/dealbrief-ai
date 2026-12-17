# Prompt 1 — Karthikeya: workflow lead and integration

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own the application orchestration and final integration.

## Owned files
- `app.py`
- `services/workflow.py`
- `docs/INTEGRATION_CONTRACTS.md` (only after team agreement)

## Tasks
1. Inspect the existing repository; do not overwrite working code without understanding it.
2. Create the Streamlit app shell and route the user's actions to the service layer.
3. Implement `process_meeting(deal_id, transcript)` by calling Pranay's deal lookup, Dumbledor's extraction and Pydantic validation.
4. Implement `approve_and_retain_meeting(...)` by saving the approved record through Pranay and retaining it through dhar.
5. Implement `prepare_brief(deal_id, question)` by loading deal and pending commitments, calling dhar Recall, then Dumbledor briefing generation.
6. Return a consistent result object to Nishitha's UI, including `status`, `data`, `warnings` and `errors` where appropriate.
7. Handle dependency failures honestly: if memory save fails, show `memory_status=pending`; never claim it was retained.
8. Add integration tests or coordinate test fixtures with Influencer.

## Non-goals
- Do not implement the Hindsight SDK directly; call `services/memory.py`.
- Do not implement OpenRouter requests directly; call `services/llm.py`.
- Do not build database SQL directly; call `services/deals.py`.
- Do not add telephony, CRM integrations or multi-agent frameworks.

## Acceptance test
A user creates/selects a deal, submits a transcript, reviews facts, approves the meeting, and later gets a briefing that includes facts from that approved meeting with evidence. Demonstrate the empty-memory case too.

## Delivery
Commit on `feat/workflow-karthikeya`, run tests, push the branch, open a PR and report blockers.
