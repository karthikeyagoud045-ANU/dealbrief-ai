"""Unit tests for DealBrief AI schemas, SQLite persistence, services, and seed data."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from database.db import get_applied_migrations, get_connection, init_db
from database.seed import seed_sample_data
from models.schemas import (
    ApprovalStatus,
    CommitmentStatus,
    DealCreate,
    DealStage,
    DealUpdate,
    ExtractedCommitment,
    ExtractedFact,
    Fact,
    FactStatus,
    MeetingBrief,
    MeetingExtraction,
    MemorySyncStatus,
    Participant,
    Stakeholder,
    StakeholderSentiment,
)
from services.deals import (
    DealNotFoundError,
    DuplicateDealError,
    DuplicateMeetingError,
    approve_meeting,
    create_deal,
    get_confirmed_deal_facts,
    get_deal,
    get_meeting,
    get_meetings,
    get_pending_commitments,
    list_briefings,
    list_commitments,
    list_confirmed_facts,
    list_deals,
    list_meetings,
    list_open_commitments,
    list_stakeholders,
    reject_meeting,
    save_approved_meeting,
    save_briefing,
    save_meeting,
    update_commitment_status,
    update_deal,
    update_memory_sync_status,
)
from services.llm import MeetingExtraction as OpenRouterMeetingExtraction


@pytest.fixture()
def db_file(tmp_path: Path) -> Path:
    """Provide an isolated initialized SQLite database path per test."""
    db_path = tmp_path / "dealbrief_test.db"
    init_db(db_path)
    return db_path


def _sample_extraction(*, commitment_id: str | None = None) -> MeetingExtraction:
    return MeetingExtraction(
        summary="Discovery call covering security requirements and pilot rollout.",
        needs=["Automated shift briefings"],
        concerns=["Requires SOC 2 Type II documentation"],
        decisions=["Run 2-week sandbox evaluation"],
        facts=[
            ExtractedFact(
                category="need",
                summary="Customer needs automated shift briefings across 4 hubs.",
                evidence_quote="We need automated shift briefings across 4 hubs.",
                confidence=0.95,
            ),
            ExtractedFact(
                category="concern",
                summary="Customer requires SOC 2 Type II attestation before production.",
                evidence_quote="We require SOC 2 Type II before production.",
                confidence=0.92,
            ),
        ],
        stakeholders=[
            Stakeholder(
                name="Alex Morgan",
                role="VP Operations",
                sentiment=StakeholderSentiment.POSITIVE,
            )
        ],
        attendees=["Alex Morgan", "Jordan Patel"],
        commitments=[
            ExtractedCommitment(
                id=commitment_id,
                description="Send SOC 2 Type II attestation packet",
                owner="Jordan Patel",
                due_date=date(2026, 2, 10),
                status=CommitmentStatus.OPEN,
                evidence_quote="I will send the SOC 2 packet by February 10.",
            )
        ],
        next_steps=["Review SOC 2 packet with IT security"],
        recommended_stage=DealStage.PROPOSAL,
    )


def test_init_db_is_idempotent_and_creates_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "clean.db"
    init_db(db_path)
    init_db(db_path)

    migrations = get_applied_migrations(db_path)
    assert [m["version"] for m in migrations] == [1, 2]

    with get_connection(db_path) as conn:
        index_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index';"
        ).fetchall()
        index_names = {row["name"] for row in index_rows}

    expected_indexes = {
        "idx_meetings_deal_id",
        "idx_meetings_meeting_date",
        "idx_meetings_approval_status",
        "idx_meetings_memory_sync_status",
        "idx_commitments_deal_id",
        "idx_commitments_status",
        "idx_commitments_deal_status",
    }
    assert expected_indexes.issubset(index_names)


def test_create_list_get_and_update_deal(db_file: Path) -> None:
    created = create_deal(
        DealCreate(
            company_name="Acme Freight",
            deal_name="Acme Dispatch Pilot",
            stage=DealStage.DISCOVERY,
            owner_name="Jordan Patel",
            estimated_value=120000.0,
            currency="usd",
        ),
        db_path=db_file,
    )

    assert created.id
    assert created.currency == "USD"
    assert created.hindsight_bank_id == f"deal-{created.id}"
    assert created.created_at == created.updated_at

    fetched = get_deal(created.id, db_path=db_file)
    assert fetched is not None
    assert fetched.company_name == "Acme Freight"
    assert fetched.stage == DealStage.DISCOVERY

    assert get_deal("nonexistent-deal", db_path=db_file) is None

    all_deals = list_deals(db_path=db_file)
    assert len(all_deals) == 1
    assert all_deals[0].id == created.id

    updated = update_deal(
        created.id,
        DealUpdate(stage=DealStage.PROPOSAL, estimated_value=150000.0),
        db_path=db_file,
    )
    assert updated.stage == DealStage.PROPOSAL
    assert updated.estimated_value == 150000.0
    assert updated.updated_at >= updated.created_at

    with pytest.raises(DuplicateDealError):
        create_deal(
            DealCreate(
                id=created.id,
                company_name="Duplicate Corp",
                deal_name="Dup",
            ),
            db_path=db_file,
        )


def test_reject_meeting_for_nonexistent_deal(db_file: Path) -> None:
    with pytest.raises(DealNotFoundError):
        save_meeting(
            deal_id="missing-deal-id",
            transcript="We discussed pricing and onboarding timelines.",
            extraction=_sample_extraction(),
            approved=False,
            db_path=db_file,
        )


def test_meeting_persists_after_connection_closes_and_reopens(tmp_path: Path) -> None:
    db_path = tmp_path / "persistent.db"
    init_db(db_path)

    deal = create_deal(
        DealCreate(company_name="Vanguard Bio", deal_name="Vanguard Intake"),
        db_path=db_path,
    )
    saved = save_meeting(
        deal_id=deal.id,
        transcript="Alex Morgan: We need automated shift briefings across 4 hubs.",
        extraction=_sample_extraction(),
        approved=True,
        meeting_id="mtg-persist-01",
        meeting_date=datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc),
        title="Kickoff",
        approved_by="Jordan Patel",
        db_path=db_path,
    )
    assert saved.is_approved is True

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, raw_transcript, approval_status FROM meetings WHERE id = ?;",
            ("mtg-persist-01",),
        ).fetchone()
        assert row is not None
        assert row["approval_status"] == "approved"

    reloaded_meetings = list_meetings(deal.id, db_path=db_path)
    assert len(reloaded_meetings) == 1
    assert reloaded_meetings[0].id == "mtg-persist-01"
    assert reloaded_meetings[0].title == "Kickoff"
    assert reloaded_meetings[0].approved_json is not None
    assert len(reloaded_meetings[0].confirmed_facts) == 2


def test_foreign_keys_prevent_orphan_rows(db_file: Path) -> None:
    with get_connection(db_file) as conn:
        fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_status == 1

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO meetings (
                    id, deal_id, meeting_date, raw_transcript, extracted_json,
                    approval_status, memory_sync_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', 'pending', ?, ?);
                """,
                (
                    "orphan-mtg",
                    "no-such-deal",
                    "2026-02-01T10:00:00+00:00",
                    "Transcript text",
                    "{}",
                    "2026-02-01T10:00:00+00:00",
                    "2026-02-01T10:00:00+00:00",
                ),
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO commitments (
                    id, deal_id, meeting_id, description, owner, status,
                    evidence_quote, is_confirmed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'open', ?, 0, ?, ?);
                """,
                (
                    "orphan-cmt",
                    "no-such-deal",
                    "no-such-meeting",
                    "Do thing",
                    "Owner",
                    "Quote",
                    "2026-02-01T10:00:00+00:00",
                    "2026-02-01T10:00:00+00:00",
                ),
            )


def test_commitment_open_completed_and_other_statuses(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Orion Tech", deal_name="Orion Expansion"),
        db_path=db_file,
    )
    extraction = MeetingExtraction(
        summary="Action items assigned.",
        commitments=[
            ExtractedCommitment(
                id="cmt-open-1",
                description="Deliver architecture diagram",
                owner="Jordan Patel",
                due_date=date(2026, 2, 15),
                status=CommitmentStatus.OPEN,
                evidence_quote="I will deliver the diagram by Feb 15.",
            ),
            ExtractedCommitment(
                id="cmt-open-2",
                description="Confirm procurement contact",
                owner="Alex Morgan",
                due_date=date(2026, 2, 20),
                status=CommitmentStatus.OPEN,
                evidence_quote="I will confirm procurement contact next week.",
            ),
        ],
    )
    save_meeting(
        deal.id,
        "Transcript with two commitments.",
        extraction,
        approved=True,
        db_path=db_file,
    )

    open_items = list_open_commitments(deal.id, db_path=db_file)
    assert [c.id for c in open_items] == ["cmt-open-1", "cmt-open-2"]

    completed = update_commitment_status(
        "cmt-open-1", CommitmentStatus.COMPLETED, db_path=db_file
    )
    assert completed.status == CommitmentStatus.COMPLETED

    remaining_open = list_open_commitments(deal.id, db_path=db_file)
    assert [c.id for c in remaining_open] == ["cmt-open-2"]

    completed_list = list_commitments(
        deal.id, status=CommitmentStatus.COMPLETED, db_path=db_file
    )
    assert [c.id for c in completed_list] == ["cmt-open-1"]

    cancelled = update_commitment_status(
        "cmt-open-2", CommitmentStatus.CANCELLED, db_path=db_file
    )
    assert cancelled.status == CommitmentStatus.CANCELLED
    assert list_open_commitments(deal.id, db_path=db_file) == []


def test_duplicate_meeting_id_is_handled_safely(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Delta Systems", deal_name="Delta Core"),
        db_path=db_file,
    )
    save_meeting(
        deal.id,
        "Original transcript content.",
        _sample_extraction(commitment_id="cmt-dup-1"),
        approved=False,
        meeting_id="mtg-unique-1",
        db_path=db_file,
    )

    with pytest.raises(DuplicateMeetingError):
        save_meeting(
            deal.id,
            "Attempted overwrite transcript.",
            _sample_extraction(commitment_id="cmt-dup-2"),
            approved=True,
            meeting_id="mtg-unique-1",
            db_path=db_file,
        )

    existing = get_meeting("mtg-unique-1", db_path=db_file)
    assert existing is not None
    assert existing.raw_transcript == "Original transcript content."
    assert existing.approval_status == ApprovalStatus.PENDING
    assert existing.approved_json is None


def test_memory_sync_status_transitions(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Helios Grid", deal_name="Helios Ops"),
        db_path=db_file,
    )
    meeting = save_meeting(
        deal.id,
        "Offline-first meeting saved while Hindsight is down.",
        _sample_extraction(),
        approved=True,
        meeting_id="mtg-sync-1",
        db_path=db_file,
    )
    assert meeting.memory_sync_status == MemorySyncStatus.PENDING
    assert meeting.memory_status == MemorySyncStatus.PENDING
    assert meeting.memory_sync_error is None

    failed = update_memory_sync_status(
        "mtg-sync-1",
        MemorySyncStatus.FAILED,
        error_message="Hindsight timeout after 5000ms",
        db_path=db_file,
    )
    assert failed.memory_sync_status == MemorySyncStatus.FAILED
    assert failed.memory_sync_error == "Hindsight timeout after 5000ms"

    synced = update_memory_sync_status(
        "mtg-sync-1",
        MemorySyncStatus.SYNCED,
        db_path=db_file,
    )
    assert synced.memory_sync_status == MemorySyncStatus.SYNCED
    assert synced.memory_sync_error is None


def test_unapproved_facts_not_exposed_as_confirmed_until_approved(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Summit Retail", deal_name="Summit Deal Desk"),
        db_path=db_file,
    )
    unapproved = save_meeting(
        deal.id,
        "Raw transcript with unverified LLM extraction.",
        _sample_extraction(commitment_id="cmt-unapproved-1"),
        approved=False,
        meeting_id="mtg-unapproved-1",
        db_path=db_file,
    )

    assert unapproved.approval_status == ApprovalStatus.PENDING
    assert unapproved.approved_json is None
    assert unapproved.is_approved is False
    assert unapproved.confirmed_facts == []
    assert list_confirmed_facts(deal.id, db_path=db_file) == []
    assert list_open_commitments(deal.id, confirmed_only=True, db_path=db_file) == []
    assert list_stakeholders(deal.id, confirmed_only=True, db_path=db_file) == []

    all_open = list_open_commitments(deal.id, confirmed_only=False, db_path=db_file)
    assert len(all_open) == 1
    assert all_open[0].is_confirmed is False

    approved = approve_meeting(
        "mtg-unapproved-1",
        approved_by="Elena Morales",
        db_path=db_file,
    )
    assert approved.approval_status == ApprovalStatus.APPROVED
    assert approved.is_approved is True
    assert approved.approved_json is not None
    assert approved.approved_json.approved_by == "Elena Morales"
    assert len(list_confirmed_facts(deal.id, db_path=db_file)) == 2

    confirmed_view = get_confirmed_deal_facts(deal.id, db_path=db_file)
    assert confirmed_view.approved_meetings_count == 1
    assert confirmed_view.unapproved_meetings_count == 0
    assert len(confirmed_view.confirmed_commitments) == 1
    assert confirmed_view.confirmed_commitments[0].is_confirmed is True

    rejected = reject_meeting(
        "mtg-unapproved-1",
        rejected_by="Elena Morales",
        reason="Transcript misattributed speaker",
        db_path=db_file,
    )
    assert rejected.approval_status == ApprovalStatus.REJECTED
    assert rejected.approved_json is None
    assert list_confirmed_facts(deal.id, db_path=db_file) == []

    with get_connection(db_file) as conn:
        audit_rows = conn.execute(
            "SELECT action FROM approval_audit_log WHERE meeting_id = ? ORDER BY created_at ASC;",
            ("mtg-unapproved-1",),
        ).fetchall()
        assert [r["action"] for r in audit_rows] == ["approved", "rejected"]


def test_integration_contract_aliases_and_dict_payloads(db_file: Path) -> None:
    deal = create_deal(
        {"company_name": "Cobalt Corp", "deal_name": "Cobalt Deal", "stage": "lead"},
        db_path=db_file,
    )
    contract_extraction = MeetingExtraction(
        summary="Contract-aligned extraction.",
        participants=[Participant(name="Morgan Lee", role="VP Engineering")],
        customer_needs=[
            Fact(
                text="Needs offline audit trail",
                evidence="We need an offline audit trail.",
                status=FactStatus.INFERRED,
                confidence=0.88,
            )
        ],
        follow_up_actions=[
            ExtractedCommitment(
                id="cmt-contract-1",
                action="Send security questionnaire",
                owner="salesperson",
                status=CommitmentStatus.OPEN,
                evidence="I will send the security questionnaire.",
            )
        ],
    )
    saved = save_approved_meeting(
        deal.id,
        "mtg-contract-1",
        "Morgan Lee: We need an offline audit trail.",
        contract_extraction,
        db_path=db_file,
    )
    assert saved.is_approved is True
    assert len(get_meetings(deal.id, db_path=db_file)) == 1
    pending = get_pending_commitments(deal.id, db_path=db_file)
    assert len(pending) == 1
    assert pending[0].action == "Send security questionnaire"
    assert pending[0].evidence == "I will send the security questionnaire."

    brief = MeetingBrief(
        deal_id=deal.id,
        summary="Prepared briefing from confirmed meeting.",
        key_facts=[
            Fact(
                text="Needs offline audit trail",
                evidence="We need an offline audit trail.",
                status=FactStatus.CONFIRMED,
            )
        ],
        open_commitments=pending,
        evidence=["We need an offline audit trail."],
    )
    assert brief.deal_id == deal.id


def test_p1_briefing_history_and_schema_validation(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Lumen Labs", deal_name="Lumen Enterprise"),
        db_path=db_file,
    )
    brief = save_briefing(
        deal.id,
        "# Executive Brief\n- Confirmed milestone reached.",
        source_meeting_ids=["mtg-1"],
        confirmed_only=True,
        db_path=db_file,
    )
    history = list_briefings(deal.id, db_path=db_file)
    assert len(history) == 1
    assert history[0].id == brief.id

    with pytest.raises(ValidationError):
        DealCreate(company_name="Bad", deal_name="Deal", stage="invalid_stage")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        DealCreate(company_name="Bad", deal_name="Deal", estimated_value=-10.0)

    with pytest.raises(ValidationError):
        DealCreate(company_name="Bad", deal_name="Deal", currency="US")

    with pytest.raises(ValueError):
        save_meeting(deal.id, "   ", _sample_extraction(), approved=False, db_path=db_file)


def test_sample_seed_data_consistency_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "seeded.db"

    first_run = seed_sample_data(db_path=db_path)
    assert first_run == {"deals_created": 5, "meetings_created": 15}

    second_run = seed_sample_data(db_path=db_path)
    assert second_run == {"deals_created": 0, "meetings_created": 0}

    deals = list_deals(db_path=db_path)
    assert len(deals) == 5

    total_meetings = 0
    for deal in deals:
        meetings = list_meetings(deal.id, db_path=db_path)
        assert len(meetings) == 3
        dates = [m.meeting_date for m in meetings]
        assert dates == sorted(dates)
        total_meetings += len(meetings)

    assert total_meetings == 15

    northstar_confirmed = list_confirmed_facts("deal-northstar", db_path=db_path)
    assert all(
        "4 Midwest pilot hubs" not in fact.summary for fact in northstar_confirmed
    )
    northstar_confirmed_open = list_open_commitments(
        "deal-northstar", confirmed_only=True, db_path=db_path
    )
    assert northstar_confirmed_open == []
    northstar_all_open = list_open_commitments(
        "deal-northstar", confirmed_only=False, db_path=db_path
    )
    assert len(northstar_all_open) == 1
    assert northstar_all_open[0].is_confirmed is False


def test_init_db_migrates_legacy_ui_data(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE deals (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, company TEXT NOT NULL,
            stage TEXT DEFAULT 'prospect', created_at TEXT NOT NULL, updated_at TEXT
        );
        CREATE TABLE meetings (
            id TEXT PRIMARY KEY, deal_id TEXT NOT NULL, meeting_id TEXT NOT NULL,
            transcript TEXT NOT NULL, approved_extraction TEXT NOT NULL,
            created_at TEXT NOT NULL, memory_status TEXT DEFAULT 'pending'
        );
        CREATE UNIQUE INDEX idx_meetings_unique ON meetings(deal_id, meeting_id);
        CREATE TABLE commitments (
            id TEXT PRIMARY KEY, meeting_id TEXT NOT NULL, action TEXT NOT NULL,
            owner TEXT NOT NULL, due_date TEXT, status TEXT NOT NULL,
            evidence TEXT NOT NULL
        );
        CREATE TABLE briefings (
            id TEXT PRIMARY KEY, deal_id TEXT NOT NULL, content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    created_at = "2026-01-02T00:00:00+00:00"
    conn.execute(
        "INSERT INTO deals VALUES (?, ?, ?, ?, ?, ?)",
        ("legacy-deal", "Legacy Deal", "Acme", "prospect", created_at, None),
    )
    conn.execute(
        "INSERT INTO meetings VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy-deal_legacy-meeting",
            "legacy-deal",
            "legacy-meeting",
            "Transcript",
            json.dumps({"summary": "Imported from the original UI."}),
            created_at,
            "synced",
        ),
    )
    conn.execute(
        "INSERT INTO commitments VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy-commitment",
            "legacy-meeting",
            "Send the proposal",
            "salesperson",
            "next Friday",
            "open",
            "I will send the proposal.",
        ),
    )
    conn.commit()
    conn.close()

    init_db(db_path)

    deal = get_deal("legacy-deal", db_path=db_path)
    meeting = get_meeting("legacy-deal_legacy-meeting", db_path=db_path)
    commitments = list_open_commitments("legacy-deal", db_path=db_path)
    assert deal is not None
    assert deal.deal_name == "Legacy Deal"
    assert deal.stage == DealStage.LEAD
    assert meeting is not None
    assert meeting.approved_json is not None
    assert meeting.approved_json.extraction.summary == "Imported from the original UI."
    assert meeting.memory_sync_status == MemorySyncStatus.SYNCED
    assert commitments[0].due_date == "next Friday"

    init_db(db_path)
    assert len(list_deals(db_path=db_path)) == 1


def test_openrouter_extraction_persists_through_data_service(db_file: Path) -> None:
    deal = create_deal(
        DealCreate(company_name="Northstar Logistics", deal_name="Dispatch AI"),
        db_path=db_file,
    )
    extraction = OpenRouterMeetingExtraction(
        summary="Discovery call about dispatch automation.",
        participants=[
            {"name": "Maya Lin", "role": "VP Operations", "organization": "Northstar"}
        ],
        customer_needs=[
            {
                "text": "Automate morning dispatch summaries",
                "evidence": "We need summaries before the 7 AM handoff.",
                "status": "unconfirmed",
            }
        ],
        commitments=[
            {
                "action": "Send the security overview",
                "owner": "Jordan Patel",
                "due_date": "next Friday",
                "status": "open",
                "evidence": "I will send the security overview.",
            }
        ],
    )

    saved = save_meeting(
        deal_id=deal.id,
        transcript="Maya Lin: We need summaries before the 7 AM handoff.",
        extraction=extraction,
        approved=True,
        meeting_id="mtg-openrouter-1",
        db_path=db_file,
    )

    assert saved.approved_json is not None
    assert saved.approved_json.extraction.customer_needs[0].status == FactStatus.UNCONFIRMED
    assert saved.approved_json.extraction.participants[0].organization == "Northstar"
    commitments = list_open_commitments(deal.id, db_path=db_file)
    assert len(commitments) == 1
    assert commitments[0].owner == "Jordan Patel"
    assert commitments[0].due_date == "next Friday"
