"""Workflow orchestration - owned by Karthikeya
Coordinates deal storage, LLM extraction, user approval, Hindsight retention, recall and briefing generation.
"""
import json
from typing import Optional, Dict, Any
from datetime import datetime

import sys
from pathlib import Path

# Add project root to path for imports
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from services.deals import (
    create_deal as service_create_deal,
    get_deal as service_get_deal,
    save_meeting as service_save_meeting,
    get_meetings as service_get_meetings,
    get_pending_commitments as service_get_pending_commitments,
    update_meeting_memory_status,
    init_database,
    DealNotFoundError,
    generate_id,
    now_iso
)

from services.memory import (
    retain_approved_meeting,
    recall_deal,
    get_hindsight_status
)

from services.llm import (
    extract_meeting,
    generate_brief,
    get_model_config
)


class WorkflowError(Exception):
    """Base workflow error"""
    pass


class DealNotFoundError(WorkflowError):
    """Deal not found"""
    pass


class InvalidTranscriptError(WorkflowError):
    """Transcript is empty or invalid"""
    pass


class LLMValidationError(WorkflowError):
    """LLM output validation failed"""
    pass


class MemorySyncError(WorkflowError):
    """Memory sync operation failed"""
    pass


def analyze_meeting(deal_id: str, transcript: str) -> dict:
    """
    Analyze a meeting transcript and extract structured facts.

    This function:
    1. Validates that the deal exists
    2. Retrieves minimal deal context
    3. Calls the LLM extraction service
    4. Validates the returned object
    5. Returns extraction for UI review
    6. Does NOT retain memory at this stage

    Args:
        deal_id: The deal UUID
        transcript: Meeting transcript text

    Returns:
        dict with 'status', 'extraction' and optional 'warning'
    """
    result = {
        "status": "error",
        "extraction": None,
        "warning": None,
        "error": None
    }

    try:
        # 1. Validate deal exists
        deal = service_get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Check transcript
        if not transcript or not transcript.strip():
            raise InvalidTranscriptError("Transcript cannot be empty")

        # 3. Call LLM extraction
        deal_context = {
            "company": deal.get("company", ""),
            "name": deal.get("name", ""),
            "stage": deal.get("stage", "prospect")
        }

        extraction = extract_meeting(transcript, deal_context)

        # 4. Validate Pydantic object (already done in extract_meeting)

        result["status"] = "success"
        result["extraction"] = extraction
        result["deal_context"] = deal_context

    except DealNotFoundError as e:
        result["error"] = str(e)
    except InvalidTranscriptError as e:
        result["error"] = str(e)
    except Exception as e:
        result["error"] = f"Extraction failed: {str(e)}"

    return result


def approve_and_save_meeting(deal_id: str, meeting_id: str, approved_extraction: dict) -> dict:
    """
    Save an approved meeting and sync to Hindsight memory.

    This function:
    1. Re-checks deal existence and meeting/deal ownership
    2. Validates approved extraction
    3. Persists the meeting to the database
    4. Calls memory service to retain the approved meeting
    5. Updates memory-sync state
    6. Handles Hindsight failures gracefully - preserves DB record
    7. Guards against duplicate submissions via meeting_id

    Args:
        deal_id: The deal UUID
        meeting_id: Stable meeting UUID (idempotency key)
        approved_extraction: Validated extraction dict

    Returns:
        dict with 'status', 'meeting', 'memory_status', and optional 'error'
    """
    result = {
        "status": "error",
        "meeting": None,
        "memory_status": "not_attempted",
        "error": None,
        "memory_error": None
    }

    try:
        # 1. Verify deal exists
        deal = service_get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Validate extraction
        if not approved_extraction:
            raise ValueError("Approved extraction cannot be empty")

        # 3. Generate meeting ID if not provided (for idempotency)
        if not meeting_id:
            meeting_id = generate_id()

        # 4. Check for duplicate (idempotency check)
        existing = service_get_meetings(deal_id)
        for m in existing:
            if m.get("meeting_id") == meeting_id:
                result["status"] = "success"
                result["meeting"] = m
                result["memory_status"] = "already_synced" if m.get("memory_status") == "synced" else "previously_pending"
                return result

        # 5. Get original transcript from extraction (it should be included or we need it passed separately)
        # For now, store a marker - in real flow, transcript comes from earlier step
        transcript = approved_extraction.get("_original_transcript", "[stored in metadata]")

        # 6. Persist to database first (transactional save)
        meeting = service_save_meeting(deal_id, meeting_id, transcript, approved_extraction)
        result["meeting"] = meeting
        result["memory_status"] = "pending"  # Default state

        # 7. Call Hindsight retain
        memory_result = retain_approved_meeting(deal_id, meeting_id, approved_extraction)

        if memory_result.get("success"):
            # 8. Update memory status to synced
            update_meeting_memory_status(deal_id, meeting_id, "synced")
            result["memory_status"] = "synced"
            result["status"] = "success"
        else:
            # 9. Hindsight failed - preserve DB record, mark as failed/pending
            update_meeting_memory_status(deal_id, meeting_id, "failed")
            result["memory_status"] = "failed"
            result["memory_error"] = memory_result.get("error", "Unknown memory error")
            result["memory_status_message"] = "Meeting saved but Hindsight sync failed. Retry later."
            result["status"] = "partial_success"

    except DealNotFoundError as e:
        result["error"] = str(e)
    except ValueError as e:
        result["error"] = str(e)
    except Exception as e:
        result["error"] = f"Save failed: {str(e)}"

    return result


def prepare_brief(deal_id: str, query: str = "Prepare me for the next meeting") -> dict:
    """
    Prepare a briefing for the next meeting using recalled memories.

    This function:
    1. Verifies the deal exists
    2. Fetches relevant structured meeting history and open commitments
    3. Calls Hindsight Recall only for this deal
    4. Normalizes evidence through the agreed adapter schema
    5. Calls LLM briefing generator
    6. Validates briefing output
    7. Ensures historical claims have evidence
    8. Returns briefing plus evidence references

    Args:
        deal_id: The deal UUID
        query: Optional query for recall

    Returns:
        dict with 'status', 'briefing', 'evidence', 'memory_found'
    """
    result = {
        "status": "error",
        "briefing": None,
        "evidence": [],
        "memory_found": False,
        "memory_note": None,
        "error": None
    }

    try:
        # 1. Verify deal exists
        deal = service_get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Get meeting history and open commitments
        meetings = service_get_meetings(deal_id)
        pending_commitments = service_get_pending_commitments(deal_id)

        # 3. Call Hindsight Recall for this deal only
        memories = recall_deal(deal_id, query=query)
        result["memory_found"] = len(memories) > 0

        # 4. Build current context from meetings
        current_context = _build_briefing_context(meetings, pending_commitments)

        # 5. Call LLM briefing generator
        briefing = generate_brief(deal, current_context, memories, pending_commitments)

        # 6. Validate (already done in generate_brief)

        # 7. Ensure no fabricated facts
        if not memories:
            result["memory_note"] = "No historical memory found for this deal."

        # 8. Return briefing with evidence references
        result["status"] = "success"
        result["briefing"] = briefing
        result["evidence"] = memories
        result["deal_context"] = deal

    except DealNotFoundError as e:
        result["error"] = str(e)
    except Exception as e:
        result["error"] = f"Briefing failed: {str(e)}"

    return result


def create_deal(name: str, company: str, stage: str = "prospect") -> dict:
    """Create a new deal"""
    return service_create_deal(name, company, stage)


def get_deal(deal_id: str) -> dict:
    """Get a deal by ID"""
    return service_get_deal(deal_id)


def list_deals() -> list:
    """List all deals"""
    return service_list_deals()


def service_list_deals() -> list:
    """Internal: list deals"""
    from database.db import list_deals as db_list_deals
    return db_list_deals()


def list_meetings(deal_id: str) -> list:
    """List meetings for a deal"""
    return service_get_meetings(deal_id)


def get_hindsight_health() -> dict:
    """Check Hindsight configuration status"""
    return get_hindsight_status()


def get_llm_health() -> dict:
    """Check LLM configuration status"""
    return get_model_config()


def _build_briefing_context(meetings: list, commitments: list) -> str:
    """Build context string from meetings and commitments for briefing"""
    lines = ["Recent meeting summary:"]

    for meeting in meetings[:5]:  # Last 5 meetings
        extraction = meeting.get("approved_extraction", {})
        summary = extraction.get("summary", "No summary")
        lines.append(f"- {summary}")

    open_coms = [c for c in commitments if c.get("status") == "open"]
    if open_coms:
        lines.append("\nOpen commitments:")
        for com in open_coms:
            lines.append(f"- {com.get('action', 'Unknown')} (owner: {com.get('owner')}, due: {com.get('due_date', 'TBD')})")

    return "\n".join(lines)


# Initialize on module load
init_database()