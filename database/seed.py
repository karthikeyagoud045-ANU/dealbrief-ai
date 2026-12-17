"""Deterministic seed loader for DealBrief AI synthetic demo data."""

from __future__ import annotations

import json
from pathlib import Path

from database.db import PROJECT_ROOT, init_db
from models.schemas import DealCreate, MeetingExtraction, MemorySyncStatus
from services.deals import create_deal, get_deal, get_meeting, save_meeting

DEFAULT_SAMPLE_DATA_PATH = PROJECT_ROOT / "data" / "sample_meetings.json"


def seed_sample_data(
    sample_path: str | Path | None = None,
    *,
    db_path: str | Path | None = None,
) -> dict[str, int]:
    """Load synthetic demo deals and meetings idempotently into SQLite.

    Returns counts of newly created deals and meetings.
    """
    init_db(db_path)
    source = Path(sample_path) if sample_path is not None else DEFAULT_SAMPLE_DATA_PATH
    payload = json.loads(source.read_text(encoding="utf-8"))

    deals_created = 0
    meetings_created = 0

    for deal_item in payload.get("deals", []):
        deal_id = deal_item["id"]
        if get_deal(deal_id, db_path=db_path) is None:
            create_deal(
                DealCreate(
                    id=deal_id,
                    company_name=deal_item["company_name"],
                    deal_name=deal_item["deal_name"],
                    stage=deal_item["stage"],
                    owner_name=deal_item.get("owner_name"),
                    estimated_value=deal_item.get("estimated_value"),
                    currency=deal_item.get("currency"),
                    hindsight_bank_id=deal_item.get("hindsight_bank_id"),
                ),
                db_path=db_path,
            )
            deals_created += 1

        for meeting_item in deal_item.get("meetings", []):
            meeting_id = meeting_item["id"]
            if get_meeting(meeting_id, db_path=db_path) is not None:
                continue

            extraction = MeetingExtraction.model_validate(meeting_item["extraction"])
            save_meeting(
                deal_id=deal_id,
                transcript=meeting_item["raw_transcript"],
                extraction=extraction,
                approved=bool(meeting_item.get("approved", False)),
                meeting_id=meeting_id,
                meeting_date=meeting_item["meeting_date"],
                title=meeting_item.get("title"),
                approved_by=meeting_item.get("approved_by"),
                memory_sync_status=MemorySyncStatus(
                    meeting_item.get("memory_sync_status", "pending")
                ),
                db_path=db_path,
            )
            meetings_created += 1

    return {
        "deals_created": deals_created,
        "meetings_created": meetings_created,
    }


if __name__ == "__main__":
    summary = seed_sample_data()
    print(f"Seeded DealBrief database: {summary}")
