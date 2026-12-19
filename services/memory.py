"""Hindsight memory adapter - owned by Karthikeya

Implements deal-specific memory bank management:
- ensure_deal_bank: Create/reuse a memory bank per deal
- retain_approved_meeting: Retain approved meeting facts
- recall_deal: Recall relevant memories for briefing
"""
import os
import json
import logging
import time
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

# Configure logging (never log API keys or full transcripts)
logger = logging.getLogger(__name__)

# SDK version verified: hindsight-client 1.3.2
HINDSIGHT_AVAILABLE = False
_client = None


def _get_client() -> Optional[Any]:
    """Lazily initialize Hindsight client"""
    global _client, HINDSIGHT_AVAILABLE
    if _client is None:
        try:
            from hindsight_client import Hindsight
            api_key = os.getenv("HINDSIGHT_API_KEY")
            base_url = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.dev")
            _client = Hindsight(base_url=base_url, api_key=api_key)
            HINDSIGHT_AVAILABLE = True
            logger.info("Hindsight client initialized successfully")
        except ImportError as e:
            logger.warning(f"Hindsight client not installed: {e}")
            HINDSIGHT_AVAILABLE = False
        except Exception as e:
            logger.error(f"Failed to initialize Hindsight client: {e}")
            HINDSIGHT_AVAILABLE = False
    return _client


def get_hindsight_status() -> dict:
    """Check if Hindsight is configured and available"""
    if not os.getenv("HINDSIGHT_API_KEY"):
        return {"configured": False, "error": "HINDSIGHT_API_KEY not set"}
    if not HINDSIGHT_AVAILABLE:
        _get_client()
    if not HINDSIGHT_AVAILABLE:
        return {"configured": True, "available": False, "error": "hindsight-client not installed or initialization failed"}
    return {"configured": True, "available": True}


def _derive_bank_id(deal_id: str) -> str:
    """Derive a deterministic memory bank ID from deal ID

    This ensures the same deal always maps to the same bank
    without storing the bank ID in the deal record.
    """
    return f"deal-bank-{deal_id}"


def ensure_deal_bank(deal_id: str, deal_context: dict) -> str:
    """
    Create or retrieve a memory bank for a deal.

    Uses one bank per deal with deterministic bank ID derived from deal_id.
    The bank_id is never exposed to the UI.

    Args:
        deal_id: The deal UUID
        deal_context: Dict with 'name', 'company', 'stage' for bank metadata

    Returns:
        The memory bank ID (deterministic, derived from deal_id)

    Raises:
        RuntimeError: If Hindsight is unavailable or bank creation fails
    """
    if not HINDSIGHT_AVAILABLE:
        raise RuntimeError("Hindsight client not available")

    client = _get_client()
    if client is None:
        raise RuntimeError("Failed to initialize Hindsight client")

    bank_id = _derive_bank_id(deal_id)

    try:
        # Check if bank exists by trying to get its config
        # create_bank will either create new or return existing
        config = client.create_bank(
            bank_id=bank_id,
            name=f"Deal: {deal_context.get('name', 'Unknown')} - {deal_context.get('company', 'Unknown')}",
            mission=f"Memory bank for deal {deal_context.get('name')} at {deal_context.get('stage')} stage with {deal_context.get('company')}"
        )
        logger.info(f"Ensured memory bank for deal {deal_id}: {bank_id}")
        return bank_id
    except Exception as e:
        logger.error(f"Failed to ensure memory bank for deal {deal_id}: {e}")
        raise RuntimeError(f"Failed to create memory bank: {e}")


def retain_approved_meeting(deal_id: str, meeting_id: str, approved_extraction: Dict[str, Any]) -> Dict[str, Any]:
    """
    Retain an approved meeting in Hindsight memory.

    Called only after the salesperson approves extracted facts.
    Retains structured narrative preserving status (confirmed/inferred/unconfirmed).

    Args:
        deal_id: The deal UUID
        meeting_id: Stable meeting UUID for idempotency
        approved_extraction: Validated extraction dict from workflow

    Returns:
        Dict with 'success', 'bank_id', 'operation_id', and optional 'error'
    """
    result = {
        "success": False,
        "bank_id": None,
        "operation_id": None,
        "error": None
    }

    if not HINDSIGHT_AVAILABLE:
        result["error"] = "Hindsight client not available"
        return result

    client = _get_client()
    if client is None:
        result["error"] = "Failed to initialize Hindsight client"
        return result

    try:
        bank_id = _derive_bank_id(deal_id)
        result["bank_id"] = bank_id

        # Build structured content for retention
        # Format: preserve the difference between confirmed, inferred and unconfirmed
        content = _build_retention_content(approved_extraction, meeting_id)

        # Create unique operation ID for traceability
        operation_id = f"retain-{meeting_id}-{int(time.time())}"
        result["operation_id"] = operation_id

        # Retain to the bank with metadata
        # Note: Hindsight retain() takes (bank_id, content, options...)
        retain_result = client.retain(
            bank_id=bank_id,
            content=content,
            document_id=f"meeting-{meeting_id}",
            metadata={
                "deal_id": deal_id,
                "meeting_id": meeting_id,
                "retained_at": datetime.now(timezone.utc).isoformat()
            },
            operation_id=operation_id
        )

        result["success"] = True
        result["items_count"] = getattr(retain_result, 'items_count', 1)
        logger.info(f"Retained meeting {meeting_id} for deal {deal_id}")
        return result

    except Exception as e:
        result["error"] = str(e)
        logger.error(f"Failed to retain meeting {meeting_id} for deal {deal_id}: {e}")
        return result


def recall_deal(deal_id: str, query: str, max_tokens: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Recall relevant memories for a deal.

    Resolves the Hindsight bank ID from deal_id, restricts recall to that bank,
    and normalizes the SDK response to MemoryEvidence schema.

    Args:
        deal_id: The deal UUID
        query: User's question or meeting preparation query
        max_tokens: Optional token budget (default: 4096)

    Returns:
        List of MemoryEvidence dicts with normalized fields:
        - source: "hindsight" (or "meeting-{id}" for meeting memories)
        - fact: The recalled text
        - meeting_id: Source meeting ID if available
        - evidence: Source quote if available
        - timestamp: When the memory was created
    """
    if not HINDSIGHT_AVAILABLE:
        logger.warning("Hindsight client not available for recall")
        return []

    client = _get_client()
    if client is None:
        logger.warning("Failed to initialize Hindsight client for recall")
        return []

    try:
        bank_id = _derive_bank_id(deal_id)

        # Apply sensible default token budget
        tokens = max_tokens if max_tokens is not None else 1200

        recall_result = client.recall(
            bank_id=bank_id,
            query=query,
            max_tokens=tokens
        )

        # Normalize to List[MemoryEvidence] format
        evidence = []

        # Hindsight returns RecallResponse with 'results' containing RecallResult items
        results = getattr(recall_result, 'results', [])

        for mem in results:
            normalized = {
                "source": _get_memory_source(mem),
                "fact": _get_memory_fact(mem),
                "meeting_id": _get_memory_meeting_id(mem),
                "evidence": _get_memory_evidence(mem),
                "timestamp": _get_memory_timestamp(mem),
                # Preserve additional context if available
                "type": getattr(mem, 'type', None),
                "tags": getattr(mem, 'tags', []),
                "scores": getattr(mem, 'scores', None)
            }
            # Remove None values for cleaner output
            evidence.append({k: v for k, v in normalized.items() if v is not None})

        logger.info(f"Recalled {len(evidence)} memories for deal {deal_id}")
        return evidence

    except Exception as e:
        logger.error(f"Failed to recall for deal {deal_id}: {e}")
        raise


# Internal helper functions for content building and normalization

def _build_retention_content(approved_extraction: Dict[str, Any], meeting_id: str) -> str:
    """Build structured narrative content from approved extraction.

    Preserves the difference between confirmed, inferred and unconfirmed facts.
    """
    parts = []

    # Summary
    if approved_extraction.get("summary"):
        parts.append(f"SUMMARY: {approved_extraction['summary']}")

    # Fact types with status preservation
    for fact_type, label in [
        ("customer_needs", "Customer Need"),
        ("pain_points", "Pain Point"),
        ("objections", "Objection"),
        ("competitors", "Competitor Reference"),
        ("requirements", "Requirement"),
        ("decisions", "Decision"),
        ("pricing_discussion", "Pricing Discussion")
    ]:
        for fact in approved_extraction.get(fact_type, []):
            if isinstance(fact, dict):
                text = fact.get("text", "")
                status = fact.get("status", "unknown")
                evidence = fact.get("evidence", "")
                confidence = fact.get("confidence")

                parts.append(f"{label} [status: {status}]")
                parts.append(f"  Text: {text}")
                if evidence:
                    parts.append(f"  Evidence: {evidence}")
                if confidence:
                    parts.append(f"  Confidence: {confidence:.0%}")

    # Commitments (high priority)
    for com in approved_extraction.get("commitments", []):
        if isinstance(com, dict):
            action = com.get("action", "Unknown")
            owner = com.get("owner", "unknown")
            due = com.get("due_date", "TBD")
            status = com.get("status", "unknown")
            evidence = com.get("evidence", "")

            parts.append(f"COMMITMENT [status: {status}]")
            parts.append(f"  Action: {action}")
            parts.append(f"  Owner: {owner}")
            parts.append(f"  Due: {due}")
            if evidence:
                parts.append(f"  Evidence: {evidence}")

    # Follow-up actions
    for fua in approved_extraction.get("follow_up_actions", []):
        if isinstance(fua, dict):
            parts.append(f"FOLLOW-UP ACTION [{fua.get('status', 'unknown')}]")
            parts.append(f"  {fua.get('action', 'Unknown')}")

    # Open questions
    for q in approved_extraction.get("unknowns", []):
        parts.append(f"OPEN QUESTION: {q}")

    return "\n\n".join(parts)


def _get_memory_source(mem: Any) -> str:
    """Extract source from memory result"""
    if hasattr(mem, 'metadata') and mem.metadata:
        return f"meeting-{mem.metadata.get('meeting_id', 'unknown')}"
    return "hindsight"


def _get_memory_fact(mem: Any) -> str:
    """Extract fact/text from memory result"""
    if hasattr(mem, 'text'):
        return mem.text
    if hasattr(mem, 'content'):
        return mem.content
    return str(mem)


def _get_memory_meeting_id(mem: Any) -> str:
    """Extract meeting_id from memory metadata"""
    if hasattr(mem, 'metadata') and mem.metadata:
        return mem.metadata.get('meeting_id', '')
    return ''


def _get_memory_evidence(mem: Any) -> str:
    """Extract evidence/source_quote from memory result"""
    if hasattr(mem, 'source_quote'):
        return mem.source_quote
    if hasattr(mem, 'source_fact_ids') and mem.source_fact_ids:
        return f"Source fact IDs: {mem.source_fact_ids}"
    return ''


def _get_memory_timestamp(mem: Any) -> Optional[str]:
    """Extract timestamp from memory result"""
    if hasattr(mem, 'occurred_start'):
        return mem.occurred_start
    if hasattr(mem, 'mentioned_at'):
        return mem.mentioned_at
    return None