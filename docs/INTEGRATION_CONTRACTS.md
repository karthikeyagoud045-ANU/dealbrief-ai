# Shared integration contracts

Agree these signatures and data shapes before coding. If a change is needed, discuss it in the team chat and update this file before implementation.

## Core flow

1. `extract_meeting(transcript, deal_context) -> MeetingExtraction`
2. UI shows extracted facts and the user approves/edits them.
3. `save_meeting(deal_id, transcript, approved_extraction) -> MeetingRecord`
4. `retain_meeting(deal_id, meeting_record) -> RetainResult`
5. `recall_deal(deal_id, query, max_tokens=1200) -> list[MemoryEvidence]`
6. `generate_brief(deal, current_context, memories, pending_commitments) -> MeetingBrief`

## MeetingExtraction (Pydantic model)

- `summary: str`
- `participants: list[Participant]`
- `customer_needs: list[Fact]`
- `pain_points: list[Fact]`
- `requirements: list[Fact]`
- `objections: list[Fact]`
- `competitors: list[Fact]`
- `pricing_discussion: list[Fact]`
- `decisions: list[Fact]`
- `commitments: list[Commitment]`
- `follow_up_actions: list[Commitment]`
- `unknowns: list[str]`

`Fact` should contain `text`, `evidence` (short source quote), `status` (`confirmed`, `inferred`, or `unknown`) and optional `confidence`. Never silently upgrade inferred facts to confirmed facts.

`Commitment` should contain `action`, `owner` (`salesperson`, `customer`, or `unknown`), optional `due_date`, `status` (`open`, `done`, `cancelled`, `unknown`) and `evidence`.

## Important identifiers

- `deal_id`: stable application-generated UUID/string.
- `meeting_id`: stable application-generated UUID/string; use it as an idempotency key.
- `memory_bank_id`: resolved by backend from trusted deal metadata; never accept from browser as authoritative.

## Function contracts

### LLM module (Dumbledor)

```python
extract_meeting(transcript: str, deal_context: dict) -> MeetingExtraction

generate_brief(
    deal: dict,
    current_context: str,
    memories: list[dict],
    pending_commitments: list[dict],
) -> MeetingBrief

generate_followup_draft(deal: dict, meeting: dict, tone: str = "professional") -> str
```

### Memory module (dhar)

```python
retain_meeting(deal_id: str, meeting_id: str, approved_meeting: dict) -> dict

recall_deal(
    deal_id: str,
    query: str,
    max_tokens: int = 1200,
) -> list[dict]
```

### Deal/data module (Pranay)

```python
create_deal(payload: dict) -> dict
list_deals() -> list[dict]
get_deal(deal_id: str) -> dict
save_meeting(deal_id: str, meeting_id: str, transcript: str, approved_extraction: dict) -> dict
get_meetings(deal_id: str) -> list[dict]
get_pending_commitments(deal_id: str) -> list[dict]
```

### Workflow module (Karthikeya)

```python
process_meeting(deal_id: str, transcript: str) -> dict
approve_and_retain_meeting(deal_id: str, meeting_id: str, approved_extraction: dict) -> dict
prepare_brief(deal_id: str, question: str = "Prepare me for the next meeting") -> dict
```

## Error handling contract

- Missing/invalid credentials: show configuration error; never expose secret values.
- LLM timeout/rate limit: return a user-readable retry message; do not save partial extraction as approved.
- Hindsight unavailable: save approved meeting transactionally in SQLite with `memory_status=pending`; provide a retry/sync action. Do not claim memory was saved.
- Duplicate `meeting_id`: do not create duplicate meeting or duplicate memory event; return existing record or safe retry outcome.
- No memories: state that no relevant history was found; do not invent history.

## Ownership boundaries

- Karthikeya owns orchestration only.
- dhar owns Hindsight adapter only.
- Dumbledor owns LLM adapter and prompts only.
- Nishitha(J) owns UI pages/components only.
- Pranay(Pandu) owns schemas/database/deal persistence only.
- Influencer owns integrated tests/evaluation/CI/demo docs only.
