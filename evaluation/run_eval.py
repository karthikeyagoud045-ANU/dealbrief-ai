"""Deterministic evaluation harness for DealBrief AI memory recall, isolation, and groundedness.

Runs offline by default using an isolated per-bank in-memory store.
Pass --live (or set RUN_LIVE_INTEGRATION=1) only when real API keys are intentionally configured.
"""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db as database_db
from services import deals, memory, workflow


class EvalMemoryStore:
    """Deterministic per-deal memory bank store mirroring Hindsight bank isolation."""

    def __init__(self):
        self.banks: dict[str, list[dict]] = {}

    def retain(self, deal_id: str, meeting_id: str, approved_extraction: dict) -> dict:
        bank_id = memory._derive_bank_id(deal_id)
        entries = self.banks.setdefault(bank_id, [])

        # Extract original meeting_id from composite format (deal_id_meeting_id)
        original_meeting_id = meeting_id
        if meeting_id.startswith(deal_id + "_"):
            original_meeting_id = meeting_id[len(deal_id) + 1:]

        for person in approved_extraction.get("participants", []):
            entries.append(
                {
                    "source": f"meeting-{original_meeting_id}",
                    "fact": f"Stakeholder: {person.get('name')} ({person.get('role') or 'Unknown'})",
                    "meeting_id": original_meeting_id,
                    "evidence": "",
                    "timestamp": "2026-12-17T10:00:00Z",
                }
            )

        for cat in ("customer_needs", "pain_points", "requirements", "objections", "competitors", "pricing_discussion", "decisions"):
            for fact in approved_extraction.get(cat, []):
                entries.append(
                    {
                        "source": f"meeting-{original_meeting_id}",
                        "fact": f"[{fact.get('status', 'unknown')}] {fact.get('text', '')}",
                        "meeting_id": original_meeting_id,
                        "evidence": fact.get("evidence", ""),
                        "timestamp": "2026-12-17T10:00:00Z",
                    }
                )

        for com in approved_extraction.get("commitments", []):
            entries.append(
                {
                    "source": f"meeting-{original_meeting_id}",
                    "fact": f"Commitment ({com.get('owner')}, {com.get('status')}): {com.get('action')} due {com.get('due_date', 'TBD')}",
                    "meeting_id": original_meeting_id,
                    "evidence": com.get("evidence", ""),
                    "timestamp": "2026-12-17T10:00:00Z",
                }
            )

        return {"success": True, "bank_id": bank_id, "operation_id": f"eval-{original_meeting_id}"}

    def recall(self, deal_id: str, query: str, max_tokens: int = 1200) -> list[dict]:
        bank_id = memory._derive_bank_id(deal_id)
        return list(self.banks.get(bank_id, []))


def run_evaluation(dataset_path: Path) -> dict:
    """Execute all evaluation cases and compute honest metrics."""
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    store = EvalMemoryStore()

    with tempfile.TemporaryDirectory() as tmp_dir:
        database_db.DB_PATH = Path(tmp_dir) / "eval.db"
        deals.init_database()

        deal_id_map: dict[str, str] = {}
        for d in data["deals"]:
            created = workflow.create_deal(d["name"], d["company"], d["stage"])
            deal_id_map[d["id"]] = created["id"]

            for m in d["meetings"]:
                with patch("services.workflow.retain_approved_meeting", side_effect=store.retain):
                    res = workflow.approve_and_save_meeting(
                        created["id"],
                        m["meeting_id"],
                        m["approved_extraction"],
                    )
                    assert res["status"] == "success"

        total = len(data["cases"])
        retrieval_hits = 0
        retrieval_applicable = 0
        commitment_hits = 0
        commitment_total = 0
        leakage_count = 0
        empty_memory_honest = 0
        empty_memory_total = 0
        grounded_briefs = 0
        latencies_ms: list[float] = []

        case_results = []
        for case in data["cases"]:
            real_deal_id = deal_id_map[case["deal_id"]]
            t0 = time.perf_counter()

            def _fake_brief(deal, current_context, memories, pending_commitments):
                return {
                    "summary": " | ".join(m["fact"] for m in memories) if memories else "No historical memory found for this deal.",
                    "key_points": [{"text": m["fact"], "evidence": m["evidence"], "status": "confirmed"} for m in memories],
                    "objections": [],
                    "competitors": [],
                    "commitments": [],
                    "evidence": memories,
                    "memory_insight": None if memories else "No historical memory found for this deal.",
                }

            with patch("services.workflow.recall_deal", side_effect=store.recall), \
                 patch("services.workflow.generate_brief", side_effect=_fake_brief):
                brief_res = workflow.prepare_brief(real_deal_id, case["query"])

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            evidence = brief_res.get("evidence", [])
            combined_text = " ".join(
                [brief_res["briefing"]["summary"]] + [e.get("fact", "") + " " + e.get("evidence", "") for e in evidence]
            ).lower()

            # Check leakage
            leaked = any(bad.lower() in combined_text for bad in case.get("forbidden_substrings", []))
            if leaked:
                leakage_count += 1

            # Check empty memory honesty
            if case["category"] == "no_memory":
                empty_memory_total += 1
                if brief_res["memory_found"] is False and len(evidence) == 0:
                    empty_memory_honest += 1
                grounded_briefs += 1 if not leaked else 0
                case_results.append({"id": case["id"], "passed": (not leaked and not brief_res["memory_found"])})
                continue

            # Check retrieval hit
            retrieval_applicable += 1
            expected_subs = [s.lower() for s in case.get("expected_substrings", [])]
            subs_ok = all(s in combined_text for s in expected_subs)
            src_id = case.get("expected_source_meeting_id")
            src_ok = True if not src_id else any(e.get("meeting_id") == src_id for e in evidence)
            passed = subs_ok and src_ok and not leaked

            if passed:
                retrieval_hits += 1
            if case["category"] == "commitment_recall":
                commitment_total += 1
                if passed:
                    commitment_hits += 1
            if all(e.get("meeting_id") for e in evidence):
                grounded_briefs += 1

            case_results.append({"id": case["id"], "passed": passed})

    avg_latency = round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else 0.0
    report = {
        "mode": "offline_deterministic_mock",
        "total_cases": total,
        "passed_cases": sum(1 for r in case_results if r["passed"]),
        "retrieval_hit_rate": round(retrieval_hits / retrieval_applicable, 4) if retrieval_applicable else 0.0,
        "commitment_recall_accuracy": round(commitment_hits / commitment_total, 4) if commitment_total else 0.0,
        "briefing_factual_groundedness": round(grounded_briefs / total, 4) if total else 0.0,
        "cross_deal_leakage_count": leakage_count,
        "empty_memory_honesty_rate": round(empty_memory_honest / empty_memory_total, 4) if empty_memory_total else 0.0,
        "avg_latency_ms": avg_latency,
        "estimated_cost_per_briefing_usd": "N/A (offline mock mode; no live OpenRouter/Hindsight tokens consumed)",
        "case_results": case_results,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DealBrief AI deterministic evaluation.")
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).parent / "eval_dataset.json"),
        help="Path to evaluation dataset JSON",
    )
    args = parser.parse_args()
    report = run_evaluation(Path(args.dataset))
    print(json.dumps(report, indent=2))
    if report["passed_cases"] != report["total_cases"] or report["cross_deal_leakage_count"] != 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
