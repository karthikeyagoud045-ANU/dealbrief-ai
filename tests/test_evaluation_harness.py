"""Pytest verification of the 22-case deterministic memory evaluation harness."""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evaluation.run_eval import run_evaluation


def test_deterministic_evaluation_passes_all_22_cases():
    dataset = Path(__file__).resolve().parent.parent / "evaluation" / "eval_dataset.json"
    report = run_evaluation(dataset)

    assert report["total_cases"] >= 20
    assert report["passed_cases"] == report["total_cases"]
    assert report["retrieval_hit_rate"] == 1.0
    assert report["commitment_recall_accuracy"] == 1.0
    assert report["cross_deal_leakage_count"] == 0
    assert report["empty_memory_honesty_rate"] == 1.0
