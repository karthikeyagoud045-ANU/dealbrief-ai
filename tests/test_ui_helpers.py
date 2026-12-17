"""Unit tests for UI helper functions and frontend architecture boundaries."""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui.helpers import (
    build_followup_draft,
    extract_open_commitments,
    extract_unresolved_questions,
    format_short_date,
    get_deal_summary_metrics,
    get_fact_status_label,
    normalize_fact_status,
    sanitize_error_message,
    validate_deal_input,
    validate_transcript_input,
)


def test_validate_deal_input():
    ok, err = validate_deal_input("Acme Renewal", "Acme Corp", "discovery")
    assert ok is True
    assert err == ""

    ok, err = validate_deal_input("", "Acme Corp", "prospect")
    assert ok is False
    assert "name" in err.lower()

    ok, err = validate_deal_input("Acme", "", "prospect")
    assert ok is False
    assert "company" in err.lower()

    ok, err = validate_deal_input("Acme", "Acme Corp", "invalid_stage")
    assert ok is False
    assert "stage" in err.lower()


def test_validate_transcript_input():
    ok, _ = validate_transcript_input("")
    assert ok is False

    ok, _ = validate_transcript_input("   hi ")
    assert ok is False

    ok, err = validate_transcript_input("John (Acme): We need 99.9% uptime SLA for Q2.")
    assert ok is True
    assert err == ""


def test_fact_status_normalization():
    assert normalize_fact_status("confirmed") == "confirmed"
    assert normalize_fact_status("INFERRED") == "inferred"
    assert normalize_fact_status("unconfirmed") == "unknown"
    assert normalize_fact_status("contradicted") == "contradicted"
    assert normalize_fact_status(None) == "unknown"

    assert get_fact_status_label("unknown") == "Unconfirmed"
    assert get_fact_status_label("contradicted") == "Contradicted"


def test_extract_open_commitments_and_metrics():
    deal = {"id": "d1", "name": "Acme Deal", "company": "Acme", "stage": "proposal"}
    meetings = [
        {
            "created_at": "2026-12-10T10:00:00",
            "memory_status": "synced",
            "approved_extraction": {
                "summary": "Discovery call",
                "commitments": [
                    {"action": "Send SOC 2 report", "owner": "salesperson", "status": "open", "due_date": "2026-12-15", "evidence": "Will send Friday"},
                    {"action": "Signed NDA", "owner": "customer", "status": "done", "evidence": "Signed"},
                ],
                "follow_up_actions": [
                    {"action": "Send SOC 2 report", "owner": "salesperson", "status": "open", "evidence": "Duplicate"},
                    {"action": "Share webhook volume", "owner": "customer", "status": "open", "evidence": "Marcus will share"},
                ],
                "unknowns": ["Target go-live date?"],
            },
        },
        {
            "created_at": "2026-12-12T14:30:00",
            "memory_status": "failed",
            "approved_extraction": {"summary": "Security review"},
        },
    ]

    open_coms = extract_open_commitments(meetings)
    assert len(open_coms) == 2
    assert {c["action"] for c in open_coms} == {"Send SOC 2 report", "Share webhook volume"}

    unknowns = extract_unresolved_questions(meetings)
    assert unknowns == ["Target go-live date?"]

    metrics = get_deal_summary_metrics(deal, meetings)
    assert metrics["meeting_count"] == 2
    assert metrics["last_meeting_date"] == "2026-12-12"
    assert metrics["open_commitments_count"] == 2
    assert metrics["failed_sync_count"] == 1


def test_sanitize_error_message_hides_secrets_and_tracebacks():
    raw = "Traceback (most recent call last):\n  File 'app.py', line 1\nValueError: failed with sk-1234567890abcdef and Bearer secret_token_xyz"
    cleaned = sanitize_error_message(raw)
    assert "sk-1234567890abcdef" not in cleaned
    assert "secret_token_xyz" not in cleaned
    assert "Traceback" not in cleaned

    assert "timed out" in sanitize_error_message("Request timeout after 60s").lower()
    assert "rate-limited" in sanitize_error_message("Error 429 rate limit exceeded").lower()


def test_build_followup_draft():
    deal = {"name": "Acme Support", "company": "Acme Corp"}
    meeting = {
        "approved_extraction": {
            "summary": "Discussed 99.9% SLA and SOC 2 compliance.",
            "participants": [{"name": "Sarah Chen", "role": "VP Eng"}],
            "commitments": [
                {"action": "Send SOC 2 report", "owner": "salesperson", "due_date": "Friday", "status": "open"},
                {"action": "Share webhook metrics", "owner": "customer", "status": "open"},
            ],
            "unknowns": ["Exact seat count for Q2?"],
        }
    }
    draft = build_followup_draft(deal, meeting, tone="professional")
    assert "Acme Support" in draft["subject"]
    assert "Hi Sarah," in draft["body"]
    assert "Send SOC 2 report (by Friday)" in draft["body"]
    assert "Share webhook metrics" in draft["body"]
    assert "Exact seat count for Q2?" in draft["body"]


def test_frontend_never_imports_db_or_providers_directly():
    root = Path(__file__).resolve().parent.parent
    frontend_files = [root / "app.py"] + list((root / "ui").glob("*.py"))
    forbidden = ["import sqlite3", "from openai", "import openai", "hindsight_client"]
    for path in frontend_files:
        content = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in content, f"Forbidden direct import '{token}' found in {path.name}"


def test_format_short_date():
    assert format_short_date("2026-12-17T22:12:24") == "2026-12-17"
    assert format_short_date(None) == "—"
