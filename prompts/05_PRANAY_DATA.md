# Prompt 5 — Pranay(Pandu): deal data and persistence engineer

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own Pydantic domain schemas and SQLite persistence for the MVP.

## Owned files
- `models/schemas.py`
- `database/db.py`
- `services/deals.py`
- `data/sample_meetings.json`

## Tasks
1. Define Pydantic models for Deal, Participant, Fact, Commitment, MeetingExtraction, MeetingRecord and MeetingBrief as agreed in integration contracts.
2. Make Fact carry text, evidence, status (`confirmed`, `inferred`, `unknown`) and optional confidence.
3. Make Commitment carry action, owner, optional due date, status and evidence.
4. Set up SQLite with tables for deals, meetings, commitments and briefing records where appropriate.
5. Add stable IDs, timestamps, foreign keys and useful indexes.
6. Implement create/list/get deal, save meeting, get meeting history and get pending commitments.
7. Ensure a repeated `meeting_id` does not create duplicate rows. Use transactions when saving a meeting and its commitments.
8. Store original transcript separately from approved structured facts. Do not silently replace the original.
9. Add sample synthetic meeting records for multiple fictional companies.
10. Document the future PostgreSQL migration path; do not add PostgreSQL to the five-hour MVP.

## Non-goals
- Do not implement Hindsight memory calls.
- Do not implement OpenRouter calls.
- Do not own the Streamlit UI.

## Acceptance tests
- Create and retrieve a deal.
- Save an approved meeting and commitments.
- Query meeting history and open commitments.
- Repeated save with same meeting ID is safe.
- Data survives application restart.

## Delivery
Commit on `feat/data-pranay`, run tests, push and open a PR.
