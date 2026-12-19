"""End-to-end Streamlit AppTest suite for DealBrief AI UI."""
import os
import sys
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db as database_db
from services import deals

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _setup_temp_db(tmp_path):
    temp_db = tmp_path / "ui_test.db"
    database_db.DB_PATH = temp_db
    deals.init_database()

def _authenticate_test(at: AppTest) -> None:
    """Set up authenticated session state for testing."""
    at.session_state["authenticated"] = True
    at.session_state["auth_user"] = "admin"
    at.session_state["auth_pass"] = "changeme"


def test_no_deal_empty_state(tmp_path):
    """Verify Overview renders product title, value prop, and empty state when no deals exist."""
    _setup_temp_db(tmp_path)
    at = AppTest.from_file(APP_PATH).run()
    _authenticate_test(at)
    at.run()
    assert not at.exception
    assert any("DealBrief AI" in t.value for t in at.title)
    assert any("No deals created yet" in info.value for info in at.info)


def test_create_deal_and_no_meetings_workspace(tmp_path):
    """Verify creating a deal transitions to Deal Workspace with no-meetings empty state."""
    _setup_temp_db(tmp_path)
    at = AppTest.from_file(APP_PATH).run()
    _authenticate_test(at)
    at.run()

    # Open Create Deal form on Overview
    at.button(key="overview_create_btn").click().run()
    at.text_input(key="ov_new_name").set_value("Acme Renewal").run()
    at.text_input(key="ov_new_company").set_value("Acme Corp").run()
    at.button(key="ov_save_deal").click().run()

    assert not at.exception
    assert len(deals.list_deals()) == 1
    assert any("No meetings recorded for this deal yet" in info.value for info in at.info)


def test_extraction_failure_shows_safe_error(tmp_path):
    """Verify extraction failure displays sanitized error without stack traces or secrets."""
    _setup_temp_db(tmp_path)
    deal = deals.create_deal("Acme Renewal", "Acme Corp", "discovery")

    at = AppTest.from_file(APP_PATH).run()
    _authenticate_test(at)
    at.run()  # Let sidebar render first
    at.radio(key="nav_page").set_value("Meetings").run()

    with patch("ui.views.analyze_meeting") as mock_analyze:
        mock_analyze.return_value = {
            "status": "error",
            "error": "Extraction failed: OPENROUTER_API_KEY sk-secret123456789 not valid",
        }
        at.text_area(key="transcript_draft_input").set_value(
            "Sarah Chen: We need 99.9% uptime SLA and SOC 2 compliance."
        ).run()
        at.button(key="extract_facts_btn").click().run()

    assert not at.exception
    assert len(at.error) > 0
    err_msg = at.error[0].value
    assert "sk-secret123456789" not in err_msg
    assert "Traceback" not in err_msg


def test_approval_required_before_retain_and_memory_failure_recovery(tmp_path):
    """
    Verify:
    1. Extract Facts does NOT call approve_and_save_meeting (no Retain before approval).
    2. Clicking Approve & Save calls approve_and_save_meeting and handles partial_success (memory failure) gracefully.
    """
    _setup_temp_db(tmp_path)
    deals.create_deal("Acme Renewal", "Acme Corp", "discovery")

    sample_extraction = {
        "summary": "Discussed SOC 2 and 99.9% SLA.",
        "participants": [{"name": "Sarah Chen", "role": "VP Eng", "company": "Acme Corp"}],
        "customer_needs": [{"text": "99.9% uptime SLA", "evidence": "We need 99.9% uptime SLA", "status": "confirmed"}],
        "pain_points": [],
        "requirements": [],
        "objections": [{"text": "Migration downtime concern", "evidence": "cannot afford >2h cutover", "status": "inferred"}],
        "competitors": [],
        "pricing_discussion": [],
        "decisions": [],
        "commitments": [{"action": "Send SOC 2 report", "owner": "salesperson", "due_date": "2026-12-20", "status": "open", "evidence": "I will send SOC 2 report"}],
        "follow_up_actions": [],
        "unknowns": ["Exact go-live date?"],
    }

    at = AppTest.from_file(APP_PATH).run()
    _authenticate_test(at)
    at.run()
    at.radio(key="nav_page").set_value("Meetings").run()

    with patch("ui.views.analyze_meeting") as mock_analyze, patch("ui.views.approve_and_save_meeting") as mock_approve:
        mock_analyze.return_value = {"status": "success", "extraction": sample_extraction}
        at.text_area(key="transcript_draft_input").set_value(
            "Sarah Chen: We need 99.9% uptime SLA and SOC 2 compliance."
        ).run()
        at.button(key="extract_facts_btn").click().run()

        # Crucial: Retain/Save must NOT be called before explicit approval
        mock_approve.assert_not_called()
        assert at.button(key="approve_save_btn") is not None

        # Now simulate DB save succeeding but Hindsight memory sync failing
        mock_approve.return_value = {
            "status": "partial_success",
            "memory_status": "failed",
            "memory_status_message": "Meeting saved to SQLite, but Hindsight sync failed. Retry later.",
        }
        at.button(key="approve_save_btn").click().run()
        mock_approve.assert_called_once()

    assert not at.exception
    assert any("recoverable memory warning" in w.value.lower() for w in at.warning)


def test_prepare_brief_empty_memory_and_followup_draft(tmp_path):
    """Verify Prepare Brief handles empty memory honestly and Follow-up Draft renders editable email."""
    _setup_temp_db(tmp_path)
    deal = deals.create_deal("Acme Renewal", "Acme Corp", "proposal")

    at = AppTest.from_file(APP_PATH).run()
    _authenticate_test(at)
    at.run()
    at.radio(key="nav_page").set_value("Prepare Brief").run()

    with patch("ui.views.prepare_brief") as mock_brief:
        mock_brief.return_value = {
            "status": "success",
            "memory_found": False,
            "memory_note": "No historical memory found for this deal.",
            "evidence": [],
            "briefing": {
                "summary": "No prior meetings recorded.",
                "key_points": [],
                "objections": [],
                "competitors": [],
                "commitments": [],
                "evidence": [],
                "memory_insight": None,
            },
        }
        at.button(key="prepare_brief_btn").click().run()

    assert not at.exception
    assert any("No historical memory found" in w.value for w in at.warning)

    # Switch to Follow-up Draft
    at.radio(key="nav_page").set_value("Follow-up Draft").run()
    assert not at.exception
    assert any("Draft only" in i.value for i in at.info)
    assert "Acme Renewal" in at.text_input(key=f"fu_subj_{deal['id']}").value
