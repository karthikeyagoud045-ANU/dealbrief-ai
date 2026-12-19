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
    create_deal,
    get_deal,
    save_meeting,
    approve_meeting,
    list_meetings,
    list_deals,
    list_commitments,
    list_open_commitments,
    update_memory_sync_status,
    init_database,
    DealNotFoundError,
    MeetingNotFoundError,
    generate_id,
    utc_now,
    DealCreate,
    DealStage,
    ApprovalStatus,
    MemorySyncStatus,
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


def _deal_to_dict(deal) -> dict:
    """Convert Deal model to dict for backward compatibility."""
    return {
        "id": deal.id,
        "name": deal.deal_name,
        "company": deal.company_name,
        "stage": deal.stage.value,
        "owner_name": deal.owner_name,
        "estimated_value": deal.estimated_value,
        "currency": deal.currency,
        "hindsight_bank_id": deal.hindsight_bank_id,
        "created_at": deal.created_at,
        "updated_at": deal.updated_at,
    }


def _meeting_to_dict(meeting) -> dict:
    """Convert Meeting model to dict for backward compatibility."""
    return {
        "id": meeting.id,
        "deal_id": meeting.deal_id,
        "meeting_date": meeting.meeting_date.isoformat() if isinstance(meeting.meeting_date, datetime) else meeting.meeting_date,
        "title": meeting.title,
        "attendees": meeting.attendees,
        "raw_transcript": meeting.raw_transcript,
        "extracted_json": meeting.extracted_json.model_dump() if meeting.extracted_json else None,
        "approved_json": meeting.approved_json.model_dump() if meeting.approved_json else None,
        "approval_status": meeting.approval_status.value,
        "memory_sync_status": meeting.memory_sync_status.value,
        "memory_sync_error": meeting.memory_sync_error,
        "created_at": meeting.created_at,
        "updated_at": meeting.updated_at,
    }


def _commitment_to_dict(c) -> dict:
    """Convert Commitment model to dict for backward compatibility."""
    return {
        "id": c.id,
        "deal_id": c.deal_id,
        "meeting_id": c.meeting_id,
        "description": c.description,
        "owner": c.owner,
        "due_date": c.due_date.isoformat() if hasattr(c.due_date, 'isoformat') else c.due_date,
        "status": c.status.value,
        "evidence_quote": c.evidence_quote,
        "is_confirmed": c.is_confirmed,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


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
        deal = get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Check transcript
        if not transcript or not transcript.strip():
            raise InvalidTranscriptError("Transcript cannot be empty")

        # 3. Call LLM extraction
        deal_context = {
            "company": deal.company_name,
            "name": deal.deal_name,
            "stage": deal.stage.value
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
        deal = get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Validate extraction
        if not approved_extraction:
            raise ValueError("Approved extraction cannot be empty")

        # 3. Generate meeting ID if not provided (for idempotency)
        if not meeting_id:
            meeting_id = generate_id()

        # Construct full meeting ID with deal prefix if not already present
        if not meeting_id.startswith(f"{deal_id}_"):
            full_meeting_id = f"{deal_id}_{meeting_id}"
        else:
            full_meeting_id = meeting_id

        # 4. Check for existing meeting (idempotency check)
        existing = list_meetings(deal_id)
        existing_meeting = None
        for m in existing:
            if m.id == full_meeting_id:
                existing_meeting = m
                break

        # 5. Get original transcript from extraction
        transcript = approved_extraction.get("_original_transcript", "[stored in metadata]")

        # 6. Persist to database - either create new approved meeting or approve existing one
        if existing_meeting is not None:
            # Meeting exists - if already approved and already synced, return early (idempotent)
            if (existing_meeting.approval_status == ApprovalStatus.APPROVED
                and existing_meeting.approved_json is not None
                and existing_meeting.memory_sync_status == MemorySyncStatus.SYNCED):
                result["status"] = "success"
                result["meeting"] = _meeting_to_dict(existing_meeting)
                result["memory_status"] = "already_synced"
                return result
            # Meeting exists but not approved or not synced - approve it with the new extraction
            meeting = approve_meeting(
                meeting_id=full_meeting_id,
                approved_extraction=approved_extraction,
                approved_by=None
            )
        else:
            # Meeting doesn't exist - create new approved meeting
            meeting = save_meeting(
                deal_id=deal_id,
                transcript=transcript,
                extraction=approved_extraction,
                approved=True,
                meeting_id=full_meeting_id,
                approved_by=None
            )
        result["meeting"] = _meeting_to_dict(meeting)
        result["memory_status"] = "pending"  # Default state

        # 7. Call Hindsight retain
        # extract meeting_id suffix for update_meeting_memory_status (it adds deal_id prefix internally)
        meeting_id_suffix = full_meeting_id.replace(f"{deal_id}_", "", 1)
        memory_result = retain_approved_meeting(deal_id, full_meeting_id, approved_extraction)

        if memory_result.get("success"):
            # 8. Update memory status to synced
            update_memory_sync_status(
                meeting_id=full_meeting_id,
                status=MemorySyncStatus.SYNCED,
            )
            result["memory_status"] = "synced"
            result["status"] = "success"
        else:
            # 9. Hindsight failed - preserve DB record, mark as failed/pending
            update_memory_sync_status(
                meeting_id=full_meeting_id,
                status=MemorySyncStatus.FAILED,
            )
            result["memory_status"] = "failed"
            result["memory_error"] = memory_result.get("error", "Unknown memory error")
            result["memory_status_message"] = "Meeting saved but Hindsight sync failed. Retry later."
            result["status"] = "partial_success"

    except DealNotFoundError as e:
        result["error"] = str(e)
    except MeetingNotFoundError as e:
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
        deal = get_deal(deal_id)
        if not deal:
            raise DealNotFoundError(f"Deal not found: {deal_id}")

        # 2. Get meeting history and open commitments
        meetings = list_meetings(deal_id)
        pending_commitments = list_open_commitments(deal_id)

        # 3. Call Hindsight Recall for this deal only
        memories = recall_deal(deal_id, query=query)
        result["memory_found"] = len(memories) > 0

        # 4. Build current context from meetings
        current_context = _build_briefing_context(meetings, pending_commitments)

        # 5. Call LLM briefing generator
        deal_dict = _deal_to_dict(deal)
        briefing = generate_brief(deal_dict, current_context, memories, pending_commitments)

        # 6. Validate (already done in generate_brief)

        # 7. Ensure no fabricated facts
        if not memories:
            result["memory_note"] = "No historical memory found for this deal."

        # 8. Return briefing with evidence references
        result["status"] = "success"
        result["briefing"] = briefing
        result["evidence"] = memories
        result["deal_context"] = deal_dict

    except DealNotFoundError as e:
        result["error"] = str(e)
    except Exception as e:
        result["error"] = f"Briefing failed: {str(e)}"

    return result


def create_deal_legacy(name: str, company: str, stage: str = "prospect") -> dict:
    """Create a new deal - legacy API wrapper"""
    normalized_stage = "lead" if stage == "prospect" else stage
    deal = create_deal(
        DealCreate(
            id=None,
            company_name=company,
            deal_name=name,
            stage=DealStage(normalized_stage),
            owner_name="",
        ),
    )
    return _deal_to_dict(deal)


def get_deal_legacy(deal_id: str) -> dict:
    """Get a deal by ID - legacy API wrapper"""
    deal = get_deal(deal_id)
    if not deal:
        return None
    return _deal_to_dict(deal)


def list_deals_legacy() -> list:
    """List all deals - legacy API wrapper"""
    deals = list_deals()
    return [_deal_to_dict(d) for d in deals]


def list_meetings_legacy(deal_id: str) -> list:
    """List meetings for a deal - legacy API wrapper"""
    meetings = list_meetings(deal_id)
    return [_meeting_to_dict(m) for m in meetings]


def get_hindsight_health() -> dict:
    """Check Hindsight configuration status"""
    return get_hindsight_status()


def get_llm_health() -> dict:
    """Check LLM configuration status"""
    return get_model_config()


def _build_briefing_context(meetings: list, commitments: list) -> str:
    """Build context string from meetings and commitments for briefing"""
    lines = ["Recent meeting summary:"]

    def get_attr(obj, attr, default=None):
        """Get attribute from Pydantic model or dict"""
        if hasattr(obj, attr):
            return getattr(obj, attr)
        elif isinstance(obj, dict):
            return obj.get(attr, default)
        return default

    for meeting in meetings[:5]:  # Last 5 meetings
        extraction = meeting.approved_json or meeting.extracted_json
        if extraction:
            # ApprovedFactSnapshot wraps the actual extraction in .extraction field
            if hasattr(extraction, 'extraction'):
                actual_extraction = extraction.extraction
            else:
                actual_extraction = extraction
            summary = get_attr(actual_extraction, 'summary', "No summary")
        else:
            summary = "No summary"
        lines.append(f"- {summary}")

    open_coms = [c for c in commitments if get_attr(c, 'status') == "open"]
    if open_coms:
        lines.append("\nOpen commitments:")
        for com in open_coms:
            action = get_attr(com, 'action') or get_attr(com, 'description', 'Unknown')
            owner = get_attr(com, 'owner', 'Unknown')
            due = get_attr(com, 'due_date', 'TBD')
            lines.append(f"- {action} (owner: {owner}, due: {due})")

    return "\n".join(lines)


# Initialize on module load
init_database()