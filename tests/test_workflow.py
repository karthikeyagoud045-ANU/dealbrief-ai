"""Tests for workflow orchestration - owned by Influencer
Tests the coordination between deal storage, LLM extraction, memory retention, and briefing generation.
"""
import pytest
import json
import os
import sys
from unittest.mock import patch, MagicMock

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import workflow, deals


class TestAnalyzeMeeting:
    """Tests for analyze_meeting function"""

    def test_unknown_deal_rejected_before_llm(self, tmp_path):
        """Acceptance test: Unknown deal is rejected before calling LLM/Hindsight"""
        # Use test database
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        result = workflow.analyze_meeting("nonexistent-deal-id", "Some transcript")

        assert result["status"] == "error"
        assert "not found" in result["error"].lower()

    def test_empty_transcript_rejected(self, tmp_path):
        """Empty transcript should be rejected"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        # Create a deal first
        deal = deals.create_deal("Test Deal", "Acme Corp")

        result = workflow.analyze_meeting(deal["id"], "")

        assert result["status"] == "error"
        assert "empty" in result["error"].lower()

    @patch("services.workflow.extract_meeting")
    def test_successful_extraction(self, mock_extract, tmp_path):
        """Valid transcript returns extraction"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        # Create deal
        deal = deals.create_deal("Test Deal", "Acme Corp")

        # Mock LLM response
        mock_extract.return_value = {
            "summary": "Test summary",
            "participants": [{"name": "John", "role": "Sales"}],
            "customer_needs": [],
            "pain_points": [],
            "requirements": [],
            "objections": [],
            "competitors": [],
            "pricing_discussion": [],
            "decisions": [],
            "commitments": [],
            "follow_up_actions": [],
            "unknowns": []
        }

        result = workflow.analyze_meeting(deal["id"], "Test transcript")

        assert result["status"] == "success"
        assert result["extraction"] is not None
        assert result["extraction"]["summary"] == "Test summary"


class TestApproveAndSaveMeeting:
    """Tests for approve_and_save_meeting function"""

    def test_approving_meeting_persists_before_memory(self, tmp_path):
        """Acceptance test: Approving a meeting persists it before retaining memory"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        from uuid import uuid4

        # Create deal
        deal = deals.create_deal("Test Deal", "Acme Corp")
        meeting_id = str(uuid4())

        approved_extraction = {
            "summary": "Test meeting",
            "participants": [],
            "customer_needs": [],
            "pain_points": [],
            "requirements": [],
            "objections": [],
            "competitors": [],
            "pricing_discussion": [],
            "decisions": [],
            "commitments": [{"action": "Schedule demo", "owner": "salesperson", "due_date": "2024-01-15", "status": "open", "evidence": "John said he wants a demo"}],
            "follow_up_actions": [],
            "unknowns": []
        }

        with patch("services.memory.retain_approved_meeting") as mock_retain:
            # Simulate failed retain
            mock_retain.return_value = {"success": False, "error": "Network error", "retryable": True}

            result = workflow.approve_and_save_meeting(
                deal["id"], meeting_id, approved_extraction
            )

            # DB should have saved
            saved_meeting = deals.get_meeting(deal["id"], meeting_id)
            assert saved_meeting is not None

            # Memory status should be failed
            assert saved_meeting["memory_status"] == "failed"

            # Result should indicate partial success
            assert result["status"] == "partial_success"

    def test_failed_retain_preserves_db_record(self, tmp_path):
        """Acceptance test: If Retain fails, meeting remains saved and sync state records failure"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        from uuid import uuid4

        deal = deals.create_deal("Test Deal", "Acme Corp")
        meeting_id = str(uuid4())

        approved_extraction = {
            "summary": "Test meeting",
            "participants": [],
            "customer_needs": [],
            "pain_points": [],
            "requirements": [],
            "objections": [],
            "competitors": [],
            "pricing_discussion": [],
            "decisions": [],
            "commitments": [],
            "follow_up_actions": [],
            "unknowns": []
        }

        with patch("services.memory.retain_approved_meeting") as mock_retain:
            mock_retain.return_value = {"success": False, "error": "Hindsight unavailable", "retryable": True}

            result = workflow.approve_and_save_meeting(
                deal["id"], meeting_id, approved_extraction
            )

            # Meeting should still be in DB
            saved = deals.get_meeting(deal["id"], meeting_id)
            assert saved is not None
            assert saved["memory_status"] == "failed"

    def test_duplicate_approval_prevented(self, tmp_path):
        """Acceptance test: Duplicate approval does not create duplicate meeting/memory"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        from uuid import uuid4

        deal = deals.create_deal("Test Deal", "Acme Corp")
        meeting_id = str(uuid4())

        approved_extraction = {
            "summary": "Test meeting",
            "participants": [],
            "customer_needs": [],
            "pain_points": [],
            "requirements": [],
            "objections": [],
            "competitors": [],
            "pricing_discussion": [],
            "decisions": [],
            "commitments": [],
            "follow_up_actions": [],
            "unknowns": []
        }

        with patch("services.workflow.retain_approved_meeting") as mock_retain:
            mock_retain.return_value = {"success": True}

            # First save
            result1 = workflow.approve_and_save_meeting(
                deal["id"], meeting_id, approved_extraction
            )

            # Second save with same meeting_id
            result2 = workflow.approve_and_save_meeting(
                deal["id"], meeting_id, approved_extraction
            )

            # Should not create duplicate
            meetings = deals.get_meetings(deal["id"])
            assert len(meetings) == 1

            # Second result should indicate already exists (idempotent)
            assert result2["status"] == "success"
            assert result2["memory_status"] == "already_synced"


class TestPrepareBrief:
    """Tests for prepare_brief function"""

    def test_calls_recall_for_correct_deal_only(self, tmp_path):
        """Acceptance test: Briefing calls Recall for the correct deal only"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        deal1 = deals.create_deal("Deal 1", "Acme Corp")
        deal2 = deals.create_deal("Deal 2", "Globex Corp")

        with patch("services.workflow.recall_deal") as mock_recall:
            mock_recall.return_value = []

            result = workflow.prepare_brief(deal1["id"])

            # Should only call recall for deal1
            mock_recall.assert_called_once()
            args = mock_recall.call_args
            assert args[0][0] == deal1["id"]  # deal_id is first argument
            assert "query" in args[1]

    def test_empty_memory_no_fabricated_facts(self, tmp_path):
        """Acceptance test: Empty memory does not cause fabricated historical facts"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        deal = deals.create_deal("Test Deal", "Acme Corp")

        with patch("services.workflow.recall_deal") as mock_recall:
            with patch("services.workflow.generate_brief") as mock_brief:
                mock_recall.return_value = []  # No memories found
                mock_brief.return_value = {
                    "summary": "Briefing",
                    "key_points": [],
                    "objections": [],
                    "competitors": [],
                    "commitments": [],
                    "memory_insight": None
                }

                result = workflow.prepare_brief(deal["id"])

                assert result["status"] == "success"
                assert result["memory_found"] == False
                # Should indicate no memory found
                assert "No historical memory found" in result.get("memory_note", "") or result["memory_found"] == False


class TestIntegration:
    """End-to-end integration tests"""

    def test_end_to_end_demo_scenario(self, tmp_path):
        """Acceptance test: End-to-end demo scenario completes"""
        deals.DB_PATH = tmp_path / "test.db"
        deals.init_database()

        # 1. Create/select a deal
        deal = deals.create_deal("Acme Sales", "Acme Corporation")

        # 2. Add meeting transcript
        transcript = """
        John Smith (Acme): We're having issues with our current vendor's support.
        Jane Doe (SalesCorp): We understand. Our support SLA is 24 hours.
        John: That's important. We need a demo by next week.
        """

        # 3. Extract facts
        with patch("services.llm._openrouter_extract_meeting") as mock_extract:
            mock_extract.return_value = {
                "summary": "Support issue discussion + demo request",
                "participants": [
                    {"name": "John Smith", "role": "Buyer"},
                    {"name": "Jane Doe", "role": "Sales Rep"}
                ],
                "customer_needs": [{"text": "Better support SLA", "evidence": "We're having issues", "status": "confirmed"}],
                "pain_points": [{"text": "Current vendor support issues", "evidence": "having issues with our current vendor", "status": "confirmed"}],
                "requirements": [],
                "objections": [],
                "competitors": [{"text": "Current vendor mentioned", "evidence": "current vendor", "status": "inferred"}],
                "pricing_discussion": [],
                "decisions": [],
                "commitments": [{"action": "Schedule demo", "owner": "salesperson", "due_date": "next week", "status": "open", "evidence": "need a demo by next week"}],
                "follow_up_actions": [],
                "unknowns": []
            }

            extract_result = workflow.analyze_meeting(deal["id"], transcript)
            assert extract_result["status"] == "success"

        # 4. Approve and save
        meeting_id = "meeting-123"
        approved = extract_result["extraction"]

        with patch("services.workflow.retain_approved_meeting") as mock_retain:
            mock_retain.return_value = {"success": True}

            save_result = workflow.approve_and_save_meeting(deal["id"], meeting_id, approved)
            assert save_result["status"] == "success"
            assert save_result["memory_status"] == "synced"

        # 5. Recall and briefing
        with patch("services.workflow.recall_deal") as mock_recall:
            mock_recall.return_value = [
                {
                    "source": "meeting-123",
                    "fact": "Customer needs better support",
                    "meeting_id": "meeting-123",
                    "evidence": "We're having issues with our current vendor's support",
                    "timestamp": "2024-01-15T10:00:00Z"
                }
            ]

            with patch("services.llm._openrouter_generate_brief") as mock_brief:
                mock_brief.return_value = {
                    "summary": "Briefing for next meeting",
                    "key_points": [],
                    "objections": [],
                    "competitors": [],
                    "commitments": [approved["commitments"][0]],
                    "evidence": mock_recall.return_value,
                    "memory_insight": "Customer has support pain points"
                }

                brief_result = workflow.prepare_brief(deal["id"])
                assert brief_result["status"] == "success"
                assert brief_result["memory_found"] == True
                assert len(brief_result["evidence"]) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])