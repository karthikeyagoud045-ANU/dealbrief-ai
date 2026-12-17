"""SQLite database layer for DealBrief AI - owned by Pranay"""
import sqlite3
import json
from pathlib import Path
from contextlib import contextmanager
from typing import Optional

DB_PATH = Path("data/dealbrief.db")


@contextmanager
def get_db():
    """Context manager for database connections"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Initialize database schema"""
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS deals (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                company TEXT NOT NULL,
                stage TEXT DEFAULT 'prospect',
                created_at TEXT NOT NULL,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS meetings (
                id TEXT PRIMARY KEY,
                deal_id TEXT NOT NULL REFERENCES deals(id),
                meeting_id TEXT NOT NULL,
                transcript TEXT NOT NULL,
                approved_extraction TEXT NOT NULL,
                created_at TEXT NOT NULL,
                memory_status TEXT DEFAULT 'pending'
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_meetings_unique ON meetings(deal_id, meeting_id);

            CREATE TABLE IF NOT EXISTS commitments (
                id TEXT PRIMARY KEY,
                meeting_id TEXT NOT NULL REFERENCES meetings(meeting_id),
                action TEXT NOT NULL,
                owner TEXT NOT NULL,
                due_date TEXT,
                status TEXT NOT NULL,
                evidence TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS briefings (
                id TEXT PRIMARY KEY,
                deal_id TEXT NOT NULL REFERENCES deals(id),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_meetings_deal_id ON meetings(deal_id);
            CREATE INDEX IF NOT EXISTS idx_commitments_meeting_id ON commitments(meeting_id);
        """)


def create_deal(deal_id: str, name: str, company: str, stage: str = "prospect") -> dict:
    """Create a new deal"""
    from models.schemas import now_iso
    with get_db() as conn:
        conn.execute(
            "INSERT INTO deals (id, name, company, stage, created_at) VALUES (?, ?, ?, ?, ?)",
            (deal_id, name, company, stage, now_iso())
        )
    return get_deal(deal_id)


def get_deal(deal_id: str) -> Optional[dict]:
    """Get a deal by ID"""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
        if row:
            return dict(row)
    return None


def list_deals() -> list[dict]:
    """List all deals"""
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM deals ORDER BY created_at DESC").fetchall()
    return [dict(row) for row in rows]


def save_meeting(deal_id: str, meeting_id: str, transcript: str, approved_extraction: dict) -> dict:
    """Save a meeting with approved extraction"""
    from models.schemas import now_iso, generate_id
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO meetings (id, deal_id, meeting_id, transcript, approved_extraction, created_at, memory_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (generate_meeting_db_id(deal_id, meeting_id), deal_id, meeting_id, transcript, json.dumps(approved_extraction), now_iso(), "pending")
        )
    return get_meeting(deal_id, meeting_id)


def get_meeting(deal_id: str, meeting_id: str) -> Optional[dict]:
    """Get a meeting by deal_id and meeting_id"""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM meetings WHERE deal_id = ? AND meeting_id = ?",
            (deal_id, meeting_id)
        ).fetchone()
        if row:
            data = dict(row)
            data["approved_extraction"] = json.loads(data["approved_extraction"])
            return data
    return None


def get_meetings(deal_id: str) -> list[dict]:
    """Get all meetings for a deal"""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM meetings WHERE deal_id = ? ORDER BY created_at DESC",
            (deal_id,)
        ).fetchall()
    result = []
    for row in rows:
        data = dict(row)
        data["approved_extraction"] = json.loads(data["approved_extraction"])
        result.append(data)
    return result


def save_commitment(meeting_id: str, commitment_id: str, action: str, owner: str,
                    due_date: Optional[str], status: str, evidence: str) -> None:
    """Save a commitment linked to a meeting"""
    with get_db() as conn:
        conn.execute(
            "INSERT INTO commitments (id, meeting_id, action, owner, due_date, status, evidence) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (commitment_id, meeting_id, action, owner, due_date, status, evidence)
        )


def get_pending_commitments(deal_id: str) -> list[dict]:
    """Get all open commitments across meetings for a deal"""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT c.* FROM commitments c
            JOIN meetings m ON c.meeting_id = m.meeting_id
            WHERE m.deal_id = ? AND c.status = 'open'
        """, (deal_id,)).fetchall()
    return [dict(row) for row in rows]


def update_meeting_memory_status(deal_id: str, meeting_id: str, status: str) -> None:
    """Update the memory sync status of a meeting"""
    with get_db() as conn:
        conn.execute(
            "UPDATE meetings SET memory_status = ? WHERE deal_id = ? AND meeting_id = ?",
            (status, deal_id, meeting_id)
        )


def generate_meeting_db_id(deal_id: str, meeting_id: str) -> str:
    """Generate a stable DB ID for a meeting"""
    return f"{deal_id}_{meeting_id}"