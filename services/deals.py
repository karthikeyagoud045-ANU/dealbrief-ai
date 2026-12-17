"""Deal service layer - database interface for workflow - owned by Pranay"""
import sys
import os
from typing import Optional
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.schemas import generate_id, now_iso
from database.db import (
    init_db, create_deal as db_create_deal, get_deal as db_get_deal,
    list_deals as db_list_deals, save_meeting as db_save_meeting,
    get_meeting as db_get_meeting, get_meetings as db_get_meetings,
    get_pending_commitments as db_get_pending_commitments,
    update_meeting_memory_status as db_update_meeting_memory_status
)


def create_deal(name: str, company: str, stage: str = "prospect") -> dict:
    """Create a new deal"""
    deal_id = generate_id()
    return db_create_deal(deal_id, name, company, stage)


def list_deals() -> list[dict]:
    """List all deals"""
    return db_list_deals()


def get_deal(deal_id: str) -> dict:
    """Get a deal by ID"""
    deal = db_get_deal(deal_id)
    if not deal:
        raise DealNotFoundError(f"Deal not found: {deal_id}")
    return deal


def save_meeting(deal_id: str, meeting_id: str, transcript: str, approved_extraction: dict) -> dict:
    """Save a meeting with approved extraction"""
    return db_save_meeting(deal_id, meeting_id, transcript, approved_extraction)


def get_meetings(deal_id: str) -> list[dict]:
    """Get all meetings for a deal"""
    return db_get_meetings(deal_id)


def get_meeting(deal_id: str, meeting_id: str) -> Optional[dict]:
    """Get a specific meeting by deal_id and meeting_id"""
    return db_get_meeting(deal_id, meeting_id)


def get_pending_commitments(deal_id: str) -> list[dict]:
    """Get all open commitments for a deal"""
    return db_get_pending_commitments(deal_id)


def update_meeting_memory_status(deal_id: str, meeting_id: str, status: str) -> None:
    """Update the memory sync status of a meeting"""
    db_update_meeting_memory_status(deal_id, meeting_id, status)


def init_database():
    """Initialize the database"""
    init_db()


class DealNotFoundError(Exception):
    """Raised when a deal is not found"""
    pass


class MeetingNotFoundError(Exception):
    """Raised when a meeting is not found"""
    pass