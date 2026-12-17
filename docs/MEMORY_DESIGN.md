# Hindsight Memory Integration Design

## SDK Version

- **SDK**: `hindsight-client` version **1.3.2**
- **Installation**: `pip install hindsight-client`

## Architecture - Bank-per-Deal

Each deal has exactly one memory bank. The bank ID is deterministically derived from the deal ID and never exposed to the UI.

### Bank ID Derivation

```python
def _derive_bank_id(deal_id: str) -> str:
    return f"deal-bank-{deal_id}"
```

This ensures:
- Same deal always maps to the same bank
- No need to store bank_id in the deal record
- UI never sees raw bank IDs

## Verified SDK API Calls

### Client Initialization

```python
from hindsight_client import Hindsight

client = Hindsight(
    base_url="https://api.hindsight.dev",  # or custom endpoint
    api_key=os.getenv("HINDSIGHT_API_KEY")
)
```

### Bank Creation/Retrieval

```python
config = client.create_bank(
    bank_id="deal-bank-{deal_id}",
    name="Deal: {name} - {company}",
    mission="Memory bank for deal {name} at {stage} stage with {company}"
)
```

### Retain Call

```python
result = client.retain(
    bank_id=bank_id,
    content=content,           # Structured text content
    document_id=f"meeting-{meeting_id}",
    metadata={
        "deal_id": deal_id,
        "meeting_id": meeting_id,
        "retained_at": datetime.utcnow().isoformat()
    },
    operation_id=f"retain-{meeting_id}-{timestamp}"
)
```

### Recall Call

```python
recall_result = client.recall(
    bank_id=bank_id,
    query=query,
    max_tokens=1200          # Token budget to control cost
)

# Response structure:
# RecallResponse(results=[RecallResult(...), ...])
results = recall_result.results
for mem in results:
    text = mem.text or mem.content
    metadata = mem.metadata  # Contains meeting_id, deal_id, etc.
```

## Metadata Mapping

| Field | Source | Destination |
|-------|--------|-------------|
| deal_id | Deal record | Retention metadata; Recall bank restriction |
| meeting_id | Stable UUID | Document ID; metadata; operation_id suffix |
| meeting date | Transcript | Embedded in content structure |
| extraction status | MeetingExtraction | Preserved in content format |

## Isolation Model

1. **Bank Isolation**: Each deal has its own bank. Recall is restricted to the bank derived from the requested `deal_id`.

2. **No Cross-Deal Access**: The bank is always derived from the deal ID, never from user input. Unknown deals raise `RuntimeError`.

3. **Document IDs**: Each meeting is stored as a distinct document within the bank, identified by `meeting-{meeting_id}`.

## Error Handling and Retry Behavior

### Initialization Errors
- `HINDSIGHT_API_KEY` not set → `get_hindsight_status()` returns `{"configured": False}`
- Import failure → `HINDSIGHT_AVAILABLE = False`, graceful degradation with warning

### Bank Creation Errors
- Network issues → RuntimeError with details
- Invalid credentials → RuntimeError, caught and returned with error message

### Retain Errors
- Client unavailable → Return `{"success": False, "error": "..."}`
- Failed retention → Preserve DB record with `memory_status = "pending"`
- Errors logged with safe request IDs, never with API keys or full transcripts

### Recall Errors
- Client unavailable → Return empty list `[]`, logged with warning
- Failed recall → Return empty list `[]`, error logged

### No Retry Logic
Retries are intentionally not implemented. The workflow layer handles failed retention by retrying during manual approval or sync. This prevents infinite loops during outages.

## Cost Controls

1. **Token Budget**: Recall defaults to `max_tokens=1200`. The workflow passes this from user config.

2. **No Reflect**: Reflect is not called. It's a P2 feature that would be opt-in only.

3. **Structured Content**: Retention uses concise, structured content, not raw transcripts. This reduces token usage and improves relevance.

4. **Idempotency**: `operation_id` includes `meeting_id`, preventing duplicate retention from same meeting.

## Retention Content Format

Approved meetings are retained as structured text preserving status:

```
SUMMARY: {summary}

CUSTOMER NEED [status: confirmed]:
  Text: {need text}
  Evidence: {quote}
  Confidence: 95%

OBJECTION [status: unknown]:
  Text: {objection}

COMMITMENT [status: confirmed]:
  Action: Send proposal by Friday
  Owner: Salesperson
  Due: 2024-01-15
```

This preserves:
- **confirmed**: Facts explicitly stated
- **inferred**: Facts deduced from context
- **unknown/status**: Facts with uncertain source

## Integration Points

### From Workflow

```python
# In services/workflow.py
from services.memory import retain_approved_meeting, recall_deal

# After approval:
memory_result = retain_approved_meeting(deal_id, meeting_id, extraction)

# For briefing:
memories = recall_deal(deal_id, query, max_tokens=1200)
```

### Health Check

```python
# In services/memory.py
def get_hindsight_health() -> dict:
    return get_hindsight_status()
```

## Testing Strategy

1. **Unit Tests**: Mock `Hindsight` client, verify adapter logic
2. **Integration Test**: Opt-in only with real credentials
3. **Isolation Tests**: Verify deal A memory doesn't appear in deal B
4. **Unknown Deal Tests**: Verify rejection before SDK calls

## Security Considerations

- API key never logged
- Full transcripts never logged
- Bank IDs derived, not user-provided
- Meeting content treated as untrusted (no code execution)
- Error messages sanitized before logging

## Known Limitations

1. One bank per deal; multiple deals share single-bank-per-deal model
2. No automatic retention during analysis (requires manual approval)
3. No versioning; overwritten facts may lose history
4. Token budget is a hint; SDK may exceed it on short queries