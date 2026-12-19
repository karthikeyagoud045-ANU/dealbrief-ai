"""Service layer for managing deals, meetings, commitments, and fact approvals."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from database import db as _database
from database.db import get_connection
from pydantic import BaseModel
from models.schemas import (
    ApprovalStatus,
    ApprovedFactSnapshot,
    BriefingRecord,
    Commitment,
    CommitmentStatus,
    ConfirmedDealFacts,
    Deal,
    DealCreate,
    DealStage,
    DealUpdate,
    ExtractedCommitment,
    ExtractedFact,
    Meeting,
    MeetingExtraction,
    MemorySyncStatus,
    Stakeholder,
    generate_id,
    now_iso,
    normalize_utc_datetime,
    utc_now,
)

DB_PATH: str | Path | None = None
_last_service_db_path: str | Path | None = None
_last_database_db_path: str | Path | None = _database.DB_PATH


class DealBriefError(Exception):
    """Base exception for DealBrief persistence and service errors."""


class DealNotFoundError(DealBriefError, LookupError):
    """Raised when a referenced deal ID does not exist."""


class MeetingNotFoundError(DealBriefError, LookupError):
    """Raised when a referenced meeting ID does not exist."""


class CommitmentNotFoundError(DealBriefError, LookupError):
    """Raised when a referenced commitment ID does not exist."""


class DuplicateDealError(DealBriefError, ValueError):
    """Raised when attempting to insert a duplicate deal ID or bank ID."""


class DuplicateMeetingError(DealBriefError, ValueError):
    """Raised when attempting to overwrite or duplicate an existing meeting ID."""


def _row_to_deal(row: sqlite3.Row) -> Deal:
    return Deal(
        id=row["id"],
        company_name=row["company_name"],
        deal_name=row["deal_name"],
        stage=row["stage"],
        owner_name=row["owner_name"],
        estimated_value=row["estimated_value"],
        currency=row["currency"],
        hindsight_bank_id=row["hindsight_bank_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_meeting(row: sqlite3.Row) -> Meeting:
    extracted = MeetingExtraction.model_validate_json(row["extracted_json"])
    approved_raw = row["approved_json"]
    approved_snapshot = (
        ApprovedFactSnapshot.model_validate_json(approved_raw)
        if approved_raw is not None
        else None
    )
    attendees = json.loads(row["attendees_json"]) if row["attendees_json"] else []
    return Meeting(
        id=row["id"],
        deal_id=row["deal_id"],
        meeting_date=row["meeting_date"],
        title=row["title"],
        attendees=attendees,
        raw_transcript=row["raw_transcript"],
        extracted_json=extracted,
        approved_json=approved_snapshot,
        approval_status=row["approval_status"],
        memory_sync_status=row["memory_sync_status"],
        memory_sync_error=row["memory_sync_error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_commitment(row: sqlite3.Row) -> Commitment:
    due_raw = row["due_date"]
    try:
        due_val = date.fromisoformat(due_raw) if due_raw is not None else None
    except ValueError:
        due_val = due_raw
    return Commitment(
        id=row["id"],
        deal_id=row["deal_id"],
        meeting_id=row["meeting_id"],
        description=row["description"],
        owner=row["owner"],
        due_date=due_val,
        status=row["status"],
        evidence_quote=row["evidence_quote"],
        is_confirmed=bool(row["is_confirmed"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_stakeholder(row: sqlite3.Row) -> Stakeholder:
    return Stakeholder(
        id=row["id"],
        name=row["name"],
        role=row["role"],
        sentiment=row["sentiment"],
        notes=row["notes"],
    )


def _row_to_briefing(row: sqlite3.Row) -> BriefingRecord:
    source_ids = (
        json.loads(row["source_meeting_ids_json"])
        if row["source_meeting_ids_json"]
        else []
    )
    return BriefingRecord(
        id=row["id"],
        deal_id=row["deal_id"],
        briefing_markdown=row["briefing_markdown"],
        source_meeting_ids=source_ids,
        confirmed_only=bool(row["confirmed_only"]),
        generated_at=row["generated_at"],
    )


def create_deal_typed(
    payload: DealCreate | dict[str, object],
    *,
    db_path: str | Path | None = None,
) -> Deal:
    """Create and persist a new Deal record."""
    validated = DealCreate.model_validate(payload)
    deal_id = validated.id.strip() if validated.id else str(uuid4())
    if not deal_id:
        raise ValueError("deal id must not be empty")

    bank_id = (
        validated.hindsight_bank_id.strip()
        if validated.hindsight_bank_id
        else f"deal-{deal_id}"
    )
    now_iso = utc_now().isoformat()

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM deals WHERE id = ? OR hindsight_bank_id = ?;",
            (deal_id, bank_id),
        ).fetchone()
        if existing is not None:
            raise DuplicateDealError(
                f"Deal with id '{deal_id}' or hindsight_bank_id '{bank_id}' already exists."
            )

        conn.execute(
            """
            INSERT INTO deals (
                id,
                company_name,
                deal_name,
                stage,
                owner_name,
                estimated_value,
                currency,
                hindsight_bank_id,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                deal_id,
                validated.company_name,
                validated.deal_name,
                validated.stage.value,
                validated.owner_name,
                validated.estimated_value,
                validated.currency,
                bank_id,
                now_iso,
                now_iso,
            ),
        )
        row = conn.execute(
            "SELECT * FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        return _row_to_deal(row)


# Legacy wrapper for backward compatibility (exported as create_deal)
def create_deal(
    name: str,
    company: str,
    stage: str = "prospect",
    *,
    db_path: str | Path | None = None,
) -> dict:
    """Legacy wrapper matching original signature: create_deal(name, company, stage)."""
    # Map legacy "prospect" to current "lead"
    normalized_stage = "lead" if stage == "prospect" else stage
    deal = create_deal_typed(
        DealCreate(
            id=None,
            company_name=company,
            deal_name=name,
            stage=DealStage(normalized_stage),
            owner_name="",
        ),
        db_path=db_path,
    )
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


def list_deals_typed(*, db_path: str | Path | None = None) -> list[Deal]:
    """Return all deals ordered by creation time ascending."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM deals ORDER BY created_at ASC, company_name ASC;"
        ).fetchall()
        return [_row_to_deal(row) for row in rows]


def list_deals(*, db_path: str | Path | None = None) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Deal models."""
    deals_list = list_deals_typed(db_path=db_path)
    return [
        {
            "id": d.id,
            "name": d.deal_name,
            "company": d.company_name,
            "stage": d.stage.value,
            "owner_name": d.owner_name,
            "estimated_value": d.estimated_value,
            "currency": d.currency,
            "hindsight_bank_id": d.hindsight_bank_id,
            "created_at": d.created_at,
            "updated_at": d.updated_at,
        }
        for d in deals_list
    ]


def get_deal_typed(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> Deal | None:
    """Return a single Deal by ID, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        return _row_to_deal(row) if row is not None else None


def get_deal(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> dict | None:
    """Legacy wrapper returning dict instead of Deal model."""
    deal = get_deal_typed(deal_id, db_path=db_path)
    if deal is None:
        return None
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


def update_deal(
    deal_id: str,
    payload: DealUpdate | dict[str, object],
    *,
    db_path: str | Path | None = None,
) -> Deal:
    """Apply a partial update to an existing Deal."""
    validated = DealUpdate.model_validate(payload)
    updates = validated.model_dump(exclude_unset=True)

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        if existing is None:
            raise DealNotFoundError(f"Deal '{deal_id}' not found.")

        if not updates:
            return _row_to_deal(existing)

        column_values: list[tuple[str, object]] = []
        for field_name in (
            "company_name",
            "deal_name",
            "stage",
            "owner_name",
            "estimated_value",
            "currency",
        ):
            if field_name in updates:
                value = updates[field_name]
                if field_name == "stage" and value is not None:
                    value = value.value if hasattr(value, "value") else str(value)
                column_values.append((field_name, value))

        column_values.append(("updated_at", utc_now().isoformat()))
        set_clause = ", ".join(f"{col} = ?" for col, _ in column_values)
        params = [val for _, val in column_values] + [deal_id]

        conn.execute(
            "UPDATE deals SET " + set_clause + " WHERE id = ?;",
            params,
        )
        updated = conn.execute(
            "SELECT * FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        return _row_to_deal(updated)


def _insert_commitments_for_meeting(
    conn: sqlite3.Connection,
    *,
    deal_id: str,
    meeting_id: str,
    commitments: list[ExtractedCommitment],
    is_confirmed: bool,
    timestamp_iso: str,
) -> None:
    confirmed_int = 1 if is_confirmed else 0
    for item in commitments:
        commitment_id = item.id.strip() if item.id else str(uuid4())
        due_iso = (
            item.due_date.isoformat()
            if isinstance(item.due_date, date)
            else item.due_date
        )
        conn.execute(
            """
            INSERT INTO commitments (
                id,
                deal_id,
                meeting_id,
                description,
                owner,
                due_date,
                status,
                evidence_quote,
                is_confirmed,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                commitment_id,
                deal_id,
                meeting_id,
                item.description,
                item.owner_name or item.owner,
                due_iso,
                item.status.value,
                item.evidence_quote,
                confirmed_int,
                timestamp_iso,
                timestamp_iso,
            ),
        )


def _insert_stakeholders_for_meeting(
    conn: sqlite3.Connection,
    *,
    deal_id: str,
    meeting_id: str,
    stakeholders: list[Stakeholder],
    is_confirmed: bool,
    timestamp_iso: str,
) -> None:
    confirmed_int = 1 if is_confirmed else 0
    for person in stakeholders:
        stakeholder_id = person.id.strip() if person.id else str(uuid4())
        conn.execute(
            """
            INSERT INTO stakeholders (
                id,
                deal_id,
                meeting_id,
                name,
                role,
                sentiment,
                notes,
                is_confirmed,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                stakeholder_id,
                deal_id,
                meeting_id,
                person.name,
                person.role,
                person.sentiment.value,
                person.notes,
                confirmed_int,
                timestamp_iso,
                timestamp_iso,
            ),
        )


def save_meeting(
    deal_id: str,
    transcript: str,
    extraction: MeetingExtraction | dict[str, object],
    approved: bool = False,
    *,
    meeting_id: str | None = None,
    meeting_date: datetime | str | None = None,
    title: str | None = None,
    approved_by: str | None = None,
    memory_sync_status: MemorySyncStatus = MemorySyncStatus.PENDING,
    db_path: str | Path | None = None,
) -> Meeting:
    """Persist a meeting, its raw extraction, and commitments inside one transaction.

    When ``approved`` is False, ``approved_json`` remains None and commitments/stakeholders
    are marked ``is_confirmed=False`` so unapproved facts are never exposed as confirmed.
    """
    cleaned_transcript = transcript.strip()
    if not cleaned_transcript:
        raise ValueError("transcript must not be empty")

    validated_extraction = MeetingExtraction.model_validate(extraction)
    sync_status = MemorySyncStatus(memory_sync_status)
    resolved_meeting_id = meeting_id.strip() if meeting_id else str(uuid4())
    if not resolved_meeting_id:
        raise ValueError("meeting_id must not be empty")

    now = utc_now()
    now_iso = now.isoformat()
    resolved_meeting_date = (
        normalize_utc_datetime(meeting_date) if meeting_date is not None else now
    )

    approval_status = ApprovalStatus.APPROVED if approved else ApprovalStatus.PENDING
    approved_snapshot: ApprovedFactSnapshot | None = None
    if approved:
        approved_snapshot = ApprovedFactSnapshot(
            snapshot_version=1,
            approved_at=now,
            approved_by=approved_by,
            extraction=validated_extraction,
            confirmed_facts=validated_extraction.all_extracted_facts(),
        )

    with get_connection(db_path) as conn:
        deal_row = conn.execute(
            "SELECT id FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        if deal_row is None:
            raise DealNotFoundError(
                f"Cannot save meeting: deal '{deal_id}' does not exist."
            )

        existing_meeting = conn.execute(
            "SELECT id FROM meetings WHERE id = ?;",
            (resolved_meeting_id,),
        ).fetchone()
        if existing_meeting is not None:
            raise DuplicateMeetingError(
                f"Meeting '{resolved_meeting_id}' already exists and cannot be overwritten."
            )

        approved_json_str = (
            approved_snapshot.model_dump_json() if approved_snapshot is not None else None
        )

        attendees = validated_extraction.attendees or [
            p.name for p in validated_extraction.all_stakeholders()
        ]

        conn.execute(
            """
            INSERT INTO meetings (
                id,
                deal_id,
                meeting_date,
                title,
                attendees_json,
                raw_transcript,
                extracted_json,
                approved_json,
                approval_status,
                memory_sync_status,
                memory_sync_error,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                resolved_meeting_id,
                deal_id,
                resolved_meeting_date.isoformat(),
                title.strip() if title else None,
                json.dumps(attendees),
                cleaned_transcript,
                validated_extraction.model_dump_json(),
                approved_json_str,
                approval_status.value,
                sync_status.value,
                None,
                now_iso,
                now_iso,
            ),
        )

        _insert_commitments_for_meeting(
            conn,
            deal_id=deal_id,
            meeting_id=resolved_meeting_id,
            commitments=validated_extraction.all_commitments(),
            is_confirmed=approved,
            timestamp_iso=now_iso,
        )
        _insert_stakeholders_for_meeting(
            conn,
            deal_id=deal_id,
            meeting_id=resolved_meeting_id,
            stakeholders=validated_extraction.all_stakeholders(),
            is_confirmed=approved,
            timestamp_iso=now_iso,
        )

        if approved_snapshot is not None:
            conn.execute(
                """
                INSERT INTO approval_audit_log (
                    id, deal_id, meeting_id, action, approved_by, snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    str(uuid4()),
                    deal_id,
                    resolved_meeting_id,
                    ApprovalStatus.APPROVED.value,
                    approved_by,
                    approved_json_str,
                    now_iso,
                ),
            )

        row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (resolved_meeting_id,),
        ).fetchone()
        return _row_to_meeting(row)


def save_approved_meeting(
    deal_id: str,
    meeting_id: str,
    transcript: str,
    approved_extraction: MeetingExtraction | dict[str, object],
    *,
    meeting_date: datetime | str | None = None,
    title: str | None = None,
    approved_by: str | None = None,
    db_path: str | Path | None = None,
) -> Meeting:
    """Contract helper matching INTEGRATION_CONTRACTS.md `save_meeting(deal_id, meeting_id, transcript, approved_extraction)`."""
    return save_meeting(
        deal_id=deal_id,
        transcript=transcript,
        extraction=approved_extraction,
        approved=True,
        meeting_id=meeting_id,
        meeting_date=meeting_date,
        title=title,
        approved_by=approved_by,
        db_path=db_path,
    )


def get_meeting_typed(
    meeting_id: str,
    *,
    db_path: str | Path | None = None,
) -> Meeting | None:
    """Return a single meeting by ID, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        return _row_to_meeting(row) if row is not None else None


def list_meetings(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> list[Meeting]:
    """List all meetings for a deal ordered chronologically by meeting_date."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM meetings
            WHERE deal_id = ?
            ORDER BY meeting_date ASC, created_at ASC;
            """,
            (deal_id,),
        ).fetchall()
        return [_row_to_meeting(row) for row in rows]


def get_meeting_legacy(
    deal_id: str,
    meeting_id: str,
    *,
    db_path: str | Path | None = None,
) -> dict | None:
    """Legacy wrapper returning dict instead of Meeting model."""
    full_meeting_id = f"{deal_id}_{meeting_id}" if not meeting_id.startswith(f"{deal_id}_") else meeting_id
    meeting = get_meeting_typed(full_meeting_id, db_path=db_path)
    if meeting is None:
        return None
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
        "memory_status": meeting.memory_sync_status.value,  # legacy alias
        "memory_sync_status": meeting.memory_sync_status.value,
        "memory_sync_error": meeting.memory_sync_error,
        "created_at": meeting.created_at,
        "updated_at": meeting.updated_at,
    }


def get_meetings_legacy(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Meeting models."""
    meetings = list_meetings(deal_id, db_path=db_path)
    return [
        {
            "id": m.id,
            "deal_id": m.deal_id,
            "meeting_date": m.meeting_date.isoformat() if isinstance(m.meeting_date, datetime) else m.meeting_date,
            "title": m.title,
            "attendees": m.attendees,
            "raw_transcript": m.raw_transcript,
            "extracted_json": m.extracted_json.model_dump() if m.extracted_json else None,
            "approved_json": m.approved_json.model_dump() if m.approved_json else None,
            "approval_status": m.approval_status.value,
            "memory_sync_status": m.memory_sync_status.value,
            "memory_sync_error": m.memory_sync_error,
            "created_at": m.created_at,
            "updated_at": m.updated_at,
        }
        for m in meetings
    ]


# Legacy wrapper exported as get_meeting for backward compatibility with tests/workflow
get_meeting = get_meeting_legacy
get_meetings = get_meetings_legacy


def approve_meeting(
    meeting_id: str,
    approved_extraction: MeetingExtraction | dict[str, object] | None = None,
    *,
    approved_by: str | None = None,
    db_path: str | Path | None = None,
) -> Meeting:
    """Explicitly approve a meeting's extraction and record an immutable audit snapshot."""
    now = utc_now()
    now_iso = now.isoformat()

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        if row is None:
            raise MeetingNotFoundError(f"Meeting '{meeting_id}' not found.")

        existing = _row_to_meeting(row)
        next_version = (
            existing.approved_json.snapshot_version + 1
            if existing.approved_json is not None
            else 1
        )
        final_extraction = (
            MeetingExtraction.model_validate(approved_extraction)
            if approved_extraction is not None
            else existing.extracted_json
        )
        snapshot = ApprovedFactSnapshot(
            snapshot_version=next_version,
            approved_at=now,
            approved_by=approved_by,
            extraction=final_extraction,
            confirmed_facts=final_extraction.all_extracted_facts(),
        )
        snapshot_json = snapshot.model_dump_json()
        attendees = final_extraction.attendees or [
            p.name for p in final_extraction.all_stakeholders()
        ]

        conn.execute(
            """
            UPDATE meetings
            SET approved_json = ?,
                approval_status = ?,
                attendees_json = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                snapshot_json,
                ApprovalStatus.APPROVED.value,
                json.dumps(attendees),
                now_iso,
                meeting_id,
            ),
        )

        if approved_extraction is not None:
            conn.execute(
                "DELETE FROM commitments WHERE meeting_id = ?;",
                (meeting_id,),
            )
            _insert_commitments_for_meeting(
                conn,
                deal_id=existing.deal_id,
                meeting_id=meeting_id,
                commitments=final_extraction.all_commitments(),
                is_confirmed=True,
                timestamp_iso=now_iso,
            )
            conn.execute(
                "DELETE FROM stakeholders WHERE meeting_id = ?;",
                (meeting_id,),
            )
            _insert_stakeholders_for_meeting(
                conn,
                deal_id=existing.deal_id,
                meeting_id=meeting_id,
                stakeholders=final_extraction.all_stakeholders(),
                is_confirmed=True,
                timestamp_iso=now_iso,
            )
        else:
            conn.execute(
                """
                UPDATE commitments
                SET is_confirmed = 1, updated_at = ?
                WHERE meeting_id = ?;
                """,
                (now_iso, meeting_id),
            )
            conn.execute(
                """
                UPDATE stakeholders
                SET is_confirmed = 1, updated_at = ?
                WHERE meeting_id = ?;
                """,
                (now_iso, meeting_id),
            )

        conn.execute(
            """
            INSERT INTO approval_audit_log (
                id, deal_id, meeting_id, action, approved_by, snapshot_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                str(uuid4()),
                existing.deal_id,
                meeting_id,
                ApprovalStatus.APPROVED.value,
                approved_by,
                snapshot_json,
                now_iso,
            ),
        )

        updated_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        return _row_to_meeting(updated_row)


def reject_meeting(
    meeting_id: str,
    *,
    rejected_by: str | None = None,
    reason: str | None = None,
    db_path: str | Path | None = None,
) -> Meeting:
    """Explicitly reject a meeting extraction so it cannot be treated as confirmed."""
    now_iso = utc_now().isoformat()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        if row is None:
            raise MeetingNotFoundError(f"Meeting '{meeting_id}' not found.")

        conn.execute(
            """
            UPDATE meetings
            SET approval_status = ?,
                approved_json = NULL,
                updated_at = ?
            WHERE id = ?;
            """,
            (ApprovalStatus.REJECTED.value, now_iso, meeting_id),
        )
        conn.execute(
            """
            UPDATE commitments
            SET is_confirmed = 0, updated_at = ?
            WHERE meeting_id = ?;
            """,
            (now_iso, meeting_id),
        )
        conn.execute(
            """
            UPDATE stakeholders
            SET is_confirmed = 0, updated_at = ?
            WHERE meeting_id = ?;
            """,
            (now_iso, meeting_id),
        )
        conn.execute(
            """
            INSERT INTO approval_audit_log (
                id, deal_id, meeting_id, action, approved_by, snapshot_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                str(uuid4()),
                row["deal_id"],
                meeting_id,
                ApprovalStatus.REJECTED.value,
                rejected_by,
                json.dumps({"reason": reason}),
                now_iso,
            ),
        )
        updated_row = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        return _row_to_meeting(updated_row)


def update_memory_sync_status(
    meeting_id: str,
    status: MemorySyncStatus,
    *,
    error_message: str | None = None,
    db_path: str | Path | None = None,
) -> Meeting:
    """Update the Hindsight memory sync status for a meeting."""
    validated_status = MemorySyncStatus(status)
    now_iso = utc_now().isoformat()
    stored_error = None if validated_status == MemorySyncStatus.SYNCED else error_message

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        if row is None:
            raise MeetingNotFoundError(f"Meeting '{meeting_id}' not found.")

        conn.execute(
            """
            UPDATE meetings
            SET memory_sync_status = ?,
                memory_sync_error = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (validated_status.value, stored_error, now_iso, meeting_id),
        )
        updated = conn.execute(
            "SELECT * FROM meetings WHERE id = ?;",
            (meeting_id,),
        ).fetchone()
        return _row_to_meeting(updated)


def list_commitments(
    deal_id: str,
    *,
    status: CommitmentStatus | None = None,
    confirmed_only: bool = False,
    db_path: str | Path | None = None,
) -> list[Commitment]:
    """List commitments for a deal with optional status and confirmation filters."""
    clauses = ["deal_id = ?"]
    params: list[object] = [deal_id]

    if status is not None:
        validated_status = CommitmentStatus(status)
        clauses.append("status = ?")
        params.append(validated_status.value)

    if confirmed_only:
        clauses.append("is_confirmed = 1")

    where_sql = " AND ".join(clauses)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM commitments
            WHERE {where_sql}
            ORDER BY CASE WHEN due_date IS NULL THEN 1 ELSE 0 END ASC,
                     due_date ASC,
                     created_at ASC;
            """,
            params,
        ).fetchall()
        return [_row_to_commitment(row) for row in rows]


def list_open_commitments(
    deal_id: str,
    *,
    confirmed_only: bool = False,
    db_path: str | Path | None = None,
) -> list[Commitment]:
    """Return open commitments for a deal."""
    return list_commitments(
        deal_id,
        status=CommitmentStatus.OPEN,
        confirmed_only=confirmed_only,
        db_path=db_path,
    )


def update_commitment_status(
    commitment_id: str,
    status: CommitmentStatus,
    *,
    db_path: str | Path | None = None,
) -> Commitment:
    """Update the lifecycle status of a commitment."""
    validated_status = CommitmentStatus(status)
    now_iso = utc_now().isoformat()

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM commitments WHERE id = ?;",
            (commitment_id,),
        ).fetchone()
        if existing is None:
            raise CommitmentNotFoundError(f"Commitment '{commitment_id}' not found.")

        conn.execute(
            """
            UPDATE commitments
            SET status = ?, updated_at = ?
            WHERE id = ?;
            """,
            (validated_status.value, now_iso, commitment_id),
        )
        updated = conn.execute(
            "SELECT * FROM commitments WHERE id = ?;",
            (commitment_id,),
        ).fetchone()
        return _row_to_commitment(updated)


def list_confirmed_facts(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> list[ExtractedFact]:
    """Return strictly confirmed facts from explicitly approved meetings only."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT approved_json FROM meetings
            WHERE deal_id = ?
              AND approval_status = 'approved'
              AND approved_json IS NOT NULL
            ORDER BY meeting_date ASC, created_at ASC;
            """,
            (deal_id,),
        ).fetchall()

    confirmed: list[ExtractedFact] = []
    for row in rows:
        snapshot = ApprovedFactSnapshot.model_validate_json(row["approved_json"])
        confirmed.extend(snapshot.confirmed_facts)
    return confirmed


def list_stakeholders(
    deal_id: str,
    *,
    confirmed_only: bool = False,
    db_path: str | Path | None = None,
) -> list[Stakeholder]:
    """List stakeholders linked to a deal (P1)."""
    sql = "SELECT * FROM stakeholders WHERE deal_id = ?"
    params: list[object] = [deal_id]
    if confirmed_only:
        sql += " AND is_confirmed = 1"
    sql += " ORDER BY created_at ASC;"

    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [_row_to_stakeholder(row) for row in rows]


def get_confirmed_deal_facts(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> ConfirmedDealFacts:
    """Return an aggregated confirmed-only snapshot of facts, commitments, and stakeholders."""
    deal = get_deal(deal_id, db_path=db_path)
    if deal is None:
        raise DealNotFoundError(f"Deal '{deal_id}' not found.")

    meetings = list_meetings(deal_id, db_path=db_path)
    approved_count = sum(1 for m in meetings if m.is_approved)
    unapproved_count = len(meetings) - approved_count

    return ConfirmedDealFacts(
        deal=deal,
        approved_meetings_count=approved_count,
        unapproved_meetings_count=unapproved_count,
        confirmed_facts=list_confirmed_facts(deal_id, db_path=db_path),
        confirmed_commitments=list_commitments(
            deal_id, confirmed_only=True, db_path=db_path
        ),
        stakeholders=list_stakeholders(deal_id, confirmed_only=True, db_path=db_path),
    )


def save_briefing(
    deal_id: str,
    briefing_markdown: str,
    *,
    source_meeting_ids: list[str] | None = None,
    confirmed_only: bool = True,
    db_path: str | Path | None = None,
) -> BriefingRecord:
    """Persist an executive briefing history record for a deal (P1)."""
    record = BriefingRecord(
        deal_id=deal_id,
        briefing_markdown=briefing_markdown,
        source_meeting_ids=source_meeting_ids or [],
        confirmed_only=confirmed_only,
    )
    with get_connection(db_path) as conn:
        deal_row = conn.execute(
            "SELECT id FROM deals WHERE id = ?;",
            (deal_id,),
        ).fetchone()
        if deal_row is None:
            raise DealNotFoundError(f"Deal '{deal_id}' not found.")

        conn.execute(
            """
            INSERT INTO briefing_history (
                id, deal_id, briefing_markdown, source_meeting_ids_json, confirmed_only, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                record.id,
                record.deal_id,
                record.briefing_markdown,
                json.dumps(record.source_meeting_ids),
                1 if record.confirmed_only else 0,
                record.generated_at.isoformat(),
            ),
        )
        row = conn.execute(
            "SELECT * FROM briefing_history WHERE id = ?;",
            (record.id,),
        ).fetchone()
        return _row_to_briefing(row)


def list_briefings(
    deal_id: str,
    *,
    db_path: str | Path | None = None,
) -> list[BriefingRecord]:
    """List saved briefings for a deal newest first (P1)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM briefing_history
            WHERE deal_id = ?
            ORDER BY generated_at DESC;
            """,
            (deal_id,),
        ).fetchall()
        return [_row_to_briefing(row) for row in rows]


def init_database() -> str:
    """Compatibility entrypoint used by the original Streamlit UI."""
    global _last_service_db_path, _last_database_db_path
    service_path_changed = (
        DB_PATH is not None and DB_PATH != _last_service_db_path
    )
    database_path_changed = _database.DB_PATH != _last_database_db_path
    if service_path_changed and not database_path_changed:
        _database.DB_PATH = DB_PATH
    _last_service_db_path = DB_PATH
    result = _database.init_db()
    _last_database_db_path = _database.DB_PATH
    return result


# ---- Legacy wrapper functions for backward compatibility ----
# These maintain the old API signatures expected by workflow.py and tests


def get_deal_legacy(deal_id: str, *, db_path: str | Path | None = None) -> dict | None:
    """Legacy wrapper returning dict instead of Deal model."""
    deal = get_deal(deal_id, db_path=db_path)
    if deal is None:
        return None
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


def save_meeting_legacy(
    deal_id: str,
    transcript: str,
    extraction: dict,
    approved: bool = False,
    *,
    meeting_id: str | None = None,
    meeting_date: datetime | str | None = None,
    title: str | None = None,
    approved_by: str | None = None,
    db_path: str | Path | None = None,
) -> dict:
    """Legacy wrapper returning dict instead of Meeting model."""
    meeting = save_meeting(
        deal_id=deal_id,
        transcript=transcript,
        extraction=extraction,
        approved=approved,
        meeting_id=meeting_id,
        meeting_date=meeting_date,
        title=title,
        approved_by=approved_by,
        db_path=db_path,
    )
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


def get_meetings_legacy(deal_id: str, *, db_path: str | Path | None = None) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Meeting models."""
    meetings = list_meetings(deal_id, db_path=db_path)
    return [
        {
            "id": m.id,
            "deal_id": m.deal_id,
            "meeting_date": m.meeting_date.isoformat() if isinstance(m.meeting_date, datetime) else m.meeting_date,
            "title": m.title,
            "attendees": m.attendees,
            "raw_transcript": m.raw_transcript,
            "extracted_json": m.extracted_json.model_dump() if m.extracted_json else None,
            "approved_json": m.approved_json.model_dump() if m.approved_json else None,
            "approval_status": m.approval_status.value,
            "memory_sync_status": m.memory_sync_status.value,
            "memory_sync_error": m.memory_sync_error,
            "created_at": m.created_at,
            "updated_at": m.updated_at,
        }
        for m in meetings
    ]


def get_pending_commitments_legacy(
    deal_id: str, *, db_path: str | Path | None = None
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Commitment models."""
    commitments = list_commitments(
        deal_id, status=CommitmentStatus.OPEN, confirmed_only=True, db_path=db_path
    )
    return [
        {
            "id": c.id,
            "deal_id": c.deal_id,
            "meeting_id": c.meeting_id,
            "description": c.description,
            "owner": c.owner,
            "due_date": c.due_date.isoformat() if isinstance(c.due_date, date) else c.due_date,
            "status": c.status.value,
            "evidence_quote": c.evidence_quote,
            "is_confirmed": c.is_confirmed,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
        }
        for c in commitments
    ]


# Alias for backward compatibility with tests
get_pending_commitments = get_pending_commitments_legacy


def list_deals_legacy(
    *, db_path: str | Path | None = None
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Deal models."""
    deals = list_deals_typed(db_path=db_path)
    return [
        {
            "id": d.id,
            "name": d.deal_name,
            "company": d.company_name,
            "stage": d.stage.value,
            "owner_name": d.owner_name,
            "estimated_value": d.estimated_value,
            "currency": d.currency,
            "hindsight_bank_id": d.hindsight_bank_id,
            "created_at": d.created_at,
            "updated_at": d.updated_at,
        }
        for d in deals
    ]


def list_meetings_legacy(
    deal_id: str, *, db_path: str | Path | None = None
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Meeting models."""
    meetings = list_meetings(deal_id, db_path=db_path)
    return [
        {
            "id": m.id,
            "deal_id": m.deal_id,
            "meeting_date": m.meeting_date.isoformat() if isinstance(m.meeting_date, datetime) else m.meeting_date,
            "title": m.title,
            "attendees": m.attendees,
            "raw_transcript": m.raw_transcript,
            "extracted_json": m.extracted_json.model_dump() if m.extracted_json else None,
            "approved_json": m.approved_json.model_dump() if m.approved_json else None,
            "approval_status": m.approval_status.value,
            "memory_sync_status": m.memory_sync_status.value,
            "memory_sync_error": m.memory_sync_error,
            "created_at": m.created_at,
            "updated_at": m.updated_at,
        }
        for m in meetings
    ]


def list_commitments_legacy(
    deal_id: str,
    *,
    status: CommitmentStatus | None = None,
    confirmed_only: bool = False,
    db_path: str | Path | None = None,
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Commitment models."""
    commitments = list_commitments(
        deal_id, status=status, confirmed_only=confirmed_only, db_path=db_path
    )
    return [
        {
            "id": c.id,
            "deal_id": c.deal_id,
            "meeting_id": c.meeting_id,
            "description": c.description,
            "owner": c.owner,
            "due_date": c.due_date.isoformat() if isinstance(c.due_date, date) else c.due_date,
            "status": c.status.value,
            "evidence_quote": c.evidence_quote,
            "is_confirmed": c.is_confirmed,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
        }
        for c in commitments
    ]


def list_open_commitments_legacy(
    deal_id: str,
    *,
    confirmed_only: bool = False,
    db_path: str | Path | None = None,
) -> list[dict]:
    """Legacy wrapper returning list of dicts instead of Commitment models."""
    commitments = list_open_commitments_typed(deal_id, confirmed_only=confirmed_only, db_path=db_path)
    return [
        {
            "id": c.id,
            "deal_id": c.deal_id,
            "meeting_id": c.meeting_id,
            "description": c.description,
            "owner": c.owner,
            "due_date": c.due_date.isoformat() if isinstance(c.due_date, date) else c.due_date,
            "status": c.status.value,
            "evidence_quote": c.evidence_quote,
            "is_confirmed": c.is_confirmed,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
        }
        for c in commitments
    ]


# Aliases for backward compatibility with tests and UI
# These point to the legacy wrappers that call the _typed versions
list_deals = list_deals_legacy
list_meetings = list_meetings_legacy
list_commitments = list_commitments_legacy
list_open_commitments = list_open_commitments_legacy
# get_deal is now defined as a legacy wrapper above
get_meetings = get_meetings_legacy


def update_meeting_memory_status_legacy(
    deal_id: str,
    meeting_id: str,
    status: str,
    *,
    db_path: str | Path | None = None,
) -> dict:
    """Legacy wrapper for update_meeting_memory_status."""
    meeting = update_memory_sync_status(
        meeting_id=f"{deal_id}_{meeting_id}" if not meeting_id.startswith(f"{deal_id}_") else meeting_id,
        status=MemorySyncStatus(status),
        db_path=db_path,
    )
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


