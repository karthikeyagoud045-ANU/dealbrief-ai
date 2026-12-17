"""End-to-end acceptance tests for DealBrief AI (offline mocked + optional live integration)."""
import os
import sys
from unittest.mock import patch
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db as database_db
from services import deals, memory, workflow


class InMemoryHindsightFake:
    """Deterministic per-bank memory fake proving cross-deal isolation and recall."""

    def __init__(self):
        self.banks: dict[str, list[dict]] = {}

    def retain(self, deal_id: str, meeting_id: str, approved_extraction: dict) -> dict:
        bank_id = memory._derive_bank_id(deal_id)
        entries = self.banks.setdefault(bank_id, [])
        for cat in ("customer_needs", "pain_points", "requirements", "objections", "competitors", "pricing_discussion", "decisions"):
            for fact in approved_extraction.get(cat, []):
                entries.append(
                    {
                        "source": f"meeting-{meeting_id}",
                        "fact": f"[{fact.get('status', 'unknown')}] {fact.get('text', '')}",
                        "meeting_id": meeting_id,
                        "evidence": fact.get("evidence", ""),
                        "timestamp": "2026-12-17T10:00:00Z",
                    }
                )
        for com in approved_extraction.get("commitments", []):
            entries.append(
                {
                    "source": f"meeting-{meeting_id}",
                    "fact": f"Commitment ({com.get('owner')}): {com.get('action')} due {com.get('due_date', 'TBD')}",
                    "meeting_id": meeting_id,
                    "evidence": com.get("evidence", ""),
                    "timestamp": "2026-12-17T10:00:00Z",
                }
            )
        return {"success": True, "bank_id": bank_id, "operation_id": f"op-{meeting_id}"}

    def recall(self, deal_id: str, query: str, max_tokens: int = 1200) -> list[dict]:
        bank_id = memory._derive_bank_id(deal_id)
        return list(self.banks.get(bank_id, []))


def test_acme_systems_end_to_end_acceptance(tmp_path):
    """
    Full 8-step acceptance scenario:
    1. Create Acme Systems deal
    2. Analyze first meeting (pricing concern, competitor, technical requirement, sales commitment)
    3. Verify extraction fields
    4. Approve and retain
    5. Start new briefing request
    6. Verify recall contains previous facts
    7. Verify briefing reports those facts with evidence
    8. Query second deal and verify zero Acme leakage
    """
    database_db.DB_PATH = tmp_path / "e2e.db"
    deals.init_database()
    fake_memory = InMemoryHindsightFake()

    # 1. Create fictional deal Acme Systems
    acme = workflow.create_deal("Acme Systems Platform", "Acme Systems", "discovery")
    globex = workflow.create_deal("Globex Pilot", "Globex Corp", "prospect")

    transcript = (
        "Elena Vance (CTO, Acme Systems): Our current annual ceiling is $60,000, so $75k is too high. "
        "We are also evaluating CompetitorX. Non-negotiable technical requirement: SOC 2 Type II and 99.9% SLA. "
        "Rep: I will send the SOC 2 Type II report and revised $60k pricing sheet by Friday."
    )

    mocked_extraction = {
        "summary": "Discovery call with Acme Systems covering $60k budget ceiling, CompetitorX, and SOC 2 requirement.",
        "participants": [{"name": "Elena Vance", "role": "CTO", "company": "Acme Systems"}],
        "customer_needs": [],
        "pain_points": [],
        "requirements": [
            {"text": "SOC 2 Type II and 99.9% SLA required", "evidence": "SOC 2 Type II and 99.9% SLA", "status": "confirmed"}
        ],
        "objections": [
            {"text": "$75k pricing exceeds $60,000 annual ceiling", "evidence": "$75k is too high", "status": "confirmed"}
        ],
        "competitors": [
            {"text": "Evaluating CompetitorX", "evidence": "evaluating CompetitorX", "status": "confirmed"}
        ],
        "pricing_discussion": [
            {"text": "Annual budget ceiling $60,000", "evidence": "annual ceiling is $60,000", "status": "confirmed"}
        ],
        "decisions": [],
        "commitments": [
            {"action": "Send SOC 2 Type II report and $60k pricing sheet", "owner": "salesperson", "due_date": "Friday", "status": "open", "evidence": "I will send the SOC 2 Type II report and revised $60k pricing sheet by Friday"}
        ],
        "follow_up_actions": [],
        "unknowns": [],
    }

    def fake_brief_gen(deal, current_context, memories, pending_commitments):
        return {
            "summary": f"Briefing for {deal['company']} grounded in {len(memories)} recalled memories.",
            "key_points": [
                {"text": m["fact"], "evidence": m["evidence"], "status": "confirmed"}
                for m in memories
            ],
            "objections": [
                {"text": m["fact"], "evidence": m["evidence"], "status": "confirmed"}
                for m in memories if "$75k" in m["fact"] or "ceiling" in m["fact"]
            ],
            "competitors": [
                {"text": m["fact"], "evidence": m["evidence"], "status": "confirmed"}
                for m in memories if "CompetitorX" in m["fact"]
            ],
            "commitments": [
                {"action": "Send SOC 2 Type II report and $60k pricing sheet", "owner": "salesperson", "due_date": "Friday", "status": "open", "evidence": "by Friday"}
            ] if memories else [],
            "evidence": memories,
            "memory_insight": "Grounded in recalled memory." if memories else "No historical memory found for this deal.",
        }

    with patch("services.workflow.extract_meeting", return_value=mocked_extraction), \
         patch("services.workflow.retain_approved_meeting", side_effect=fake_memory.retain), \
         patch("services.workflow.recall_deal", side_effect=fake_memory.recall), \
         patch("services.workflow.generate_brief", side_effect=fake_brief_gen):

        # 2-3. Extract and verify fields
        analysis = workflow.analyze_meeting(acme["id"], transcript)
        assert analysis["status"] == "success"
        ext = analysis["extraction"]
        assert ext["objections"][0]["status"] == "confirmed"
        assert "CompetitorX" in ext["competitors"][0]["text"]
        assert "SOC 2" in ext["requirements"][0]["text"]
        assert ext["commitments"][0]["owner"] == "salesperson"

        # 4. Approve and retain
        save_res = workflow.approve_and_save_meeting(acme["id"], "meet-acme-001", ext)
        assert save_res["status"] == "success"
        assert save_res["memory_status"] == "synced"

        # 5-7. Start new briefing request and verify recall + evidence
        brief_res = workflow.prepare_brief(acme["id"], "Prepare me for the next meeting")
        assert brief_res["status"] == "success"
        assert brief_res["memory_found"] is True
        assert len(brief_res["evidence"]) >= 4
        recalled_text = " ".join(e["fact"] for e in brief_res["evidence"])
        assert "CompetitorX" in recalled_text
        assert "SOC 2" in recalled_text
        assert "$75k" in recalled_text
        assert "Send SOC 2 Type II report" in recalled_text
        assert len(brief_res["briefing"]["objections"]) >= 1
        assert len(brief_res["briefing"]["competitors"]) >= 1

        # 8. Query another deal and verify zero Acme leakage
        globex_brief = workflow.prepare_brief(globex["id"], "Prepare me for the next meeting")
        assert globex_brief["status"] == "success"
        assert globex_brief["memory_found"] is False
        assert globex_brief["evidence"] == []
        assert "CompetitorX" not in globex_brief["briefing"]["summary"]


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_INTEGRATION") != "1",
    reason="Live integration test skipped unless RUN_LIVE_INTEGRATION=1 is set",
)
def test_live_integration_smoke(tmp_path):
    """Optional live smoke test against real OpenRouter + Hindsight when RUN_LIVE_INTEGRATION=1."""
    assert os.getenv("OPENROUTER_API_KEY"), "OPENROUTER_API_KEY required for live test"
    database_db.DB_PATH = tmp_path / "live.db"
    deals.init_database()
    deal = workflow.create_deal("Live Smoke Deal", "Live Test Corp", "prospect")
    res = workflow.analyze_meeting(deal["id"], "John (Live Test Corp): We need 99.9% uptime SLA by Q3.")
    assert res["status"] == "success"
