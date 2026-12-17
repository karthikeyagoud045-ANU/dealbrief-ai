"""Unit tests for schemas, LLM parsing, Hindsight normalization, DB CRUD, and workflow ordering."""
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db as database_db
from models.schemas import (
    Commitment,
    Deal,
    DealCreate,
    Fact,
    MeetingBrief,
    MeetingExtraction,
    MemoryEvidence,
)
from services import deals, llm, memory, workflow


# ---------------------------------------------------------------------------
# 1. Schema Validation
# ---------------------------------------------------------------------------

def test_deal_and_meeting_schema_validation():
    deal_in = DealCreate(name="Acme Enterprise", company="Acme Corp", stage="discovery")
    assert deal_in.stage == "discovery"

    fact = Fact(text="Need 99.9% SLA", evidence="99.9% uptime", status="confirmed", confidence=0.95)
    assert fact.status == "confirmed"

    with pytest.raises(ValidationError):
        Fact(text="Bad status", evidence="quote", status="invalid_status")

    com = Commitment(action="Send SOC 2", owner="salesperson", due_date="2026-12-20", status="open", evidence="By Friday")
    assert com.owner == "salesperson"

    extraction = MeetingExtraction(
        summary="Discovery call",
        customer_needs=[fact],
        commitments=[com],
    )
    assert len(extraction.customer_needs) == 1

    brief = MeetingBrief(summary="Briefing summary", key_points=[fact], commitments=[com])
    assert brief.summary == "Briefing summary"

    mem_ev = MemoryEvidence(source="hindsight", fact="Need SLA", meeting_id="m-1", evidence="99.9% uptime")
    assert mem_ev.meeting_id == "m-1"


# ---------------------------------------------------------------------------
# 2. LLM Output Parsing (Mocked Provider)
# ---------------------------------------------------------------------------

def test_llm_extract_meeting_parses_fenced_json():
    payload = {
        "summary": "Initial call with Acme",
        "participants": [{"name": "Jane", "role": "CTO"}],
        "customer_needs": [{"text": "24/7 support", "evidence": "need 24/7 support", "status": "confirmed"}],
        "pain_points": [],
        "requirements": [],
        "objections": [],
        "competitors": [],
        "pricing_discussion": [],
        "decisions": [],
        "commitments": [],
        "follow_up_actions": [],
        "unknowns": [],
    }
    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=f"```json\n{json.dumps(payload)}\n```"))]
    )
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_resp

    with patch("services.llm._get_client", return_value=mock_client):
        result = llm.extract_meeting("Transcript text", {"company": "Acme", "name": "Deal", "stage": "prospect"})

    assert result["summary"] == "Initial call with Acme"
    assert result["customer_needs"][0]["status"] == "confirmed"


def test_llm_malformed_json_raises_llm_error():
    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="NOT VALID JSON {{{"))]
    )
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_resp

    with patch("services.llm._get_client", return_value=mock_client):
        with pytest.raises(llm.LLMError):
            llm.extract_meeting("Transcript", {"company": "Acme", "name": "Deal", "stage": "prospect"})


def test_llm_generate_brief_parses_json():
    brief_payload = {
        "summary": "Recap of prior call",
        "key_points": [{"text": "99.9% SLA", "evidence": "99.9% uptime", "status": "confirmed"}],
        "objections": [],
        "competitors": [],
        "commitments": [],
        "evidence": [],
        "memory_insight": "Customer is focused on reliability.",
    }
    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(brief_payload)))]
    )
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_resp

    with patch("services.llm._get_client", return_value=mock_client):
        res = llm.generate_brief({"company": "Acme", "name": "Deal", "stage": "proposal"}, "ctx", [], [])

    assert res["summary"] == "Recap of prior call"
    assert res["memory_insight"] == "Customer is focused on reliability."


# ---------------------------------------------------------------------------
# 3. Hindsight Response Normalization (Mocked SDK)
# ---------------------------------------------------------------------------

def test_hindsight_bank_derivation_and_recall_normalization():
    assert memory._derive_bank_id("deal-123") == "deal-bank-deal-123"

    fake_mem = SimpleNamespace(
        text="Customer requires SOC 2 Type II compliance.",
        document_id="meeting-m-101",
        context="We must have SOC 2 Type II",
        occurred_start="2026-12-10T10:00:00Z",
        metadata={"meeting_id": "m-101", "source": "meeting-m-101"},
        type="world",
        tags=["confirmed"],
        scores={"relevance": 0.92},
    )
    fake_response = SimpleNamespace(results=[fake_mem])

    mock_client = MagicMock()
    mock_client.recall.return_value = fake_response

    with patch.object(memory, "HINDSIGHT_AVAILABLE", True), patch("services.memory._get_client", return_value=mock_client):
        evidence = memory.recall_deal("deal-123", "What are the security requirements?")

    mock_client.recall.assert_called_once_with(
        bank_id="deal-bank-deal-123",
        query="What are the security requirements?",
        max_tokens=1200,
    )
    assert len(evidence) == 1
    assert evidence[0]["fact"] == "Customer requires SOC 2 Type II compliance."
    assert evidence[0]["meeting_id"] == "m-101"


# ---------------------------------------------------------------------------
# 4. Database CRUD & Commitments
# ---------------------------------------------------------------------------

def test_database_crud_and_commitments(tmp_path):
    database_db.DB_PATH = tmp_path / "crud.db"
    deals.init_database()

    d = deals.create_deal("Beta Deal", "Beta Inc", "discovery")
    assert d["name"] == "Beta Deal"
    assert deals.get_deal(d["id"])["company"] == "Beta Inc"
    assert len(deals.list_deals()) == 1

    m = deals.save_meeting(d["id"], "m-1", "raw transcript", {"summary": "Call 1"})
    assert m["memory_status"] == "pending"

    database_db.save_commitment("m-1", "c-1", "Send pricing", "salesperson", "2026-12-22", "open", "We'll send pricing")
    pending = deals.get_pending_commitments(d["id"])
    assert len(pending) == 1
    assert pending[0]["action"] == "Send pricing"

    deals.update_meeting_memory_status(d["id"], "m-1", "synced")
    assert deals.get_meeting(d["id"], "m-1")["memory_status"] == "synced"

    with pytest.raises(deals.DealNotFoundError):
        deals.get_deal("missing-deal")


# ---------------------------------------------------------------------------
# 5. Workflow Ordering & Error/Retry Behavior
# ---------------------------------------------------------------------------

def test_workflow_ordering_extract_does_not_retain(tmp_path):
    database_db.DB_PATH = tmp_path / "order.db"
    deals.init_database()
    d = deals.create_deal("Order Deal", "Order Co", "prospect")

    with patch("services.workflow.extract_meeting", return_value={"summary": "Extracted"}), \
         patch("services.workflow.retain_approved_meeting") as mock_retain:
        res = workflow.analyze_meeting(d["id"], "Customer said hello")

    assert res["status"] == "success"
    mock_retain.assert_not_called()
    assert len(deals.get_meetings(d["id"])) == 0
