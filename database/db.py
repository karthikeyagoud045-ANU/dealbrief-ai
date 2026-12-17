"""SQLite connection management, schema initialization, and migrations for DealBrief AI."""

from __future__ import annotations

import os
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "dealbrief.db"
DB_PATH_ENV_VAR = "DEALBRIEF_DB_PATH"
DB_PATH = DEFAULT_DB_PATH


def resolve_db_path(db_path: str | Path | None = None) -> str:
    """Resolve the SQLite database path and ensure its parent directory exists."""
    if db_path is None:
        env_path = os.getenv(DB_PATH_ENV_VAR)
        resolved = Path(env_path) if env_path else Path(DB_PATH)
    elif isinstance(db_path, str):
        if db_path == ":memory:" or db_path.startswith("file:"):
            return db_path
        resolved = Path(db_path)
    else:
        resolved = db_path

    resolved.parent.mkdir(parents=True, exist_ok=True)
    return str(resolved)


def open_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and safe durability pragmas."""
    target = resolve_db_path(db_path)
    conn = sqlite3.connect(
        target,
        detect_types=0,
        isolation_level=None,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if target != ":memory:" and not target.startswith("file::memory:"):
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager providing a transactional SQLite connection that always closes."""
    conn = open_connection(db_path)
    try:
        conn.execute("BEGIN;")
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


_MIGRATION_001_SQL = """
CREATE TABLE IF NOT EXISTS deals (
    id TEXT PRIMARY KEY,
    company_name TEXT NOT NULL,
    deal_name TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN ('lead', 'discovery', 'proposal', 'negotiation', 'won', 'lost')),
    owner_name TEXT,
    estimated_value REAL CHECK (estimated_value IS NULL OR estimated_value >= 0),
    currency TEXT CHECK (currency IS NULL OR length(currency) = 3),
    hindsight_bank_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    meeting_date TEXT NOT NULL,
    title TEXT,
    attendees_json TEXT NOT NULL DEFAULT '[]',
    raw_transcript TEXT NOT NULL,
    extracted_json TEXT NOT NULL,
    approved_json TEXT,
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (approval_status IN ('pending', 'approved', 'rejected')),
    memory_sync_status TEXT NOT NULL DEFAULT 'pending' CHECK (memory_sync_status IN ('pending', 'synced', 'failed')),
    memory_sync_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS commitments (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    meeting_id TEXT NOT NULL,
    description TEXT NOT NULL,
    owner TEXT NOT NULL,
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'completed', 'done', 'cancelled', 'unknown')),
    evidence_quote TEXT NOT NULL,
    is_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (is_confirmed IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE,
    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS approval_audit_log (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    meeting_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('approved', 'rejected')),
    approved_by TEXT,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE,
    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_deals_stage ON deals(stage);
CREATE INDEX IF NOT EXISTS idx_meetings_deal_id ON meetings(deal_id);
CREATE INDEX IF NOT EXISTS idx_meetings_meeting_date ON meetings(meeting_date);
CREATE INDEX IF NOT EXISTS idx_meetings_deal_date ON meetings(deal_id, meeting_date);
CREATE INDEX IF NOT EXISTS idx_meetings_approval_status ON meetings(approval_status);
CREATE INDEX IF NOT EXISTS idx_meetings_memory_sync_status ON meetings(memory_sync_status);
CREATE INDEX IF NOT EXISTS idx_commitments_deal_id ON commitments(deal_id);
CREATE INDEX IF NOT EXISTS idx_commitments_meeting_id ON commitments(meeting_id);
CREATE INDEX IF NOT EXISTS idx_commitments_status ON commitments(status);
CREATE INDEX IF NOT EXISTS idx_commitments_deal_status ON commitments(deal_id, status);
CREATE INDEX IF NOT EXISTS idx_approval_audit_meeting_id ON approval_audit_log(meeting_id);
"""

_MIGRATION_002_P1_SQL = """
CREATE TABLE IF NOT EXISTS stakeholders (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    meeting_id TEXT,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    sentiment TEXT NOT NULL DEFAULT 'unknown' CHECK (sentiment IN ('positive', 'neutral', 'skeptical', 'blocker', 'unknown')),
    notes TEXT,
    is_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (is_confirmed IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE,
    FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS briefing_history (
    id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    briefing_markdown TEXT NOT NULL,
    source_meeting_ids_json TEXT NOT NULL DEFAULT '[]',
    confirmed_only INTEGER NOT NULL DEFAULT 1 CHECK (confirmed_only IN (0, 1)),
    generated_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stakeholders_deal_id ON stakeholders(deal_id);
CREATE INDEX IF NOT EXISTS idx_stakeholders_meeting_id ON stakeholders(meeting_id);
CREATE INDEX IF NOT EXISTS idx_briefing_history_deal_id ON briefing_history(deal_id);
CREATE INDEX IF NOT EXISTS idx_briefing_history_generated_at ON briefing_history(generated_at);
"""

MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "001_initial_core_schema", _MIGRATION_001_SQL),
    (2, "002_p1_stakeholders_and_briefing_history", _MIGRATION_002_P1_SQL),
]


def init_db(db_path: str | Path | None = None) -> str:
    """Initialize SQLite schema and apply any pending migrations idempotently."""
    target = resolve_db_path(db_path)
    with get_connection(target) as conn:
        _prepare_legacy_schema(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
            """
        )
        applied_rows = conn.execute(
            "SELECT version FROM schema_migrations;"
        ).fetchall()
        applied_versions = {int(row["version"]) for row in applied_rows}

        now_iso = datetime.now(timezone.utc).isoformat()
        for version, name, sql_script in MIGRATIONS:
            if version in applied_versions:
                continue
            for statement in _split_sql_statements(sql_script):
                conn.execute(statement)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, name, applied_at)
                VALUES (?, ?, ?);
                """,
                (version, name, now_iso),
            )
        _migrate_legacy_data(conn)
    return target


def _prepare_legacy_schema(conn: sqlite3.Connection) -> None:
    """Preserve the pre-migration tables before creating the normalized schema."""
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table';"
        ).fetchall()
    }
    if "deals" not in tables:
        return

    deal_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(deals);").fetchall()
    }
    if "company_name" in deal_columns or not {"name", "company"} <= deal_columns:
        return

    for table in ("briefings", "commitments", "meetings", "deals"):
        if table in tables:
            legacy_name = f"legacy_{table}"
            if legacy_name not in tables:
                conn.execute(f'ALTER TABLE "{table}" RENAME TO "{legacy_name}";')


def _migrate_legacy_data(conn: sqlite3.Connection) -> None:
    """Copy legacy application rows into the normalized schema once."""
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table';"
        ).fetchall()
    }
    if "legacy_deals" not in tables:
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS legacy_migrations (
            name TEXT PRIMARY KEY,
            completed_at TEXT NOT NULL
        );
        """
    )
    migration_name = "legacy_ui_schema_to_normalized_v1"
    if conn.execute(
        "SELECT 1 FROM legacy_migrations WHERE name = ?;", (migration_name,)
    ).fetchone():
        return

    from models.schemas import (
        ApprovalStatus,
        ApprovedFactSnapshot,
        DealStage,
        MeetingExtraction,
        MemorySyncStatus,
        utc_now,
    )

    now = datetime.now(timezone.utc).isoformat()
    stage_map = {
        "prospect": DealStage.LEAD.value,
        "lead": DealStage.LEAD.value,
        "discovery": DealStage.DISCOVERY.value,
        "proposal": DealStage.PROPOSAL.value,
        "negotiation": DealStage.NEGOTIATION.value,
        "won": DealStage.WON.value,
        "lost": DealStage.LOST.value,
    }
    for row in conn.execute("SELECT * FROM legacy_deals;").fetchall():
        created_at = row["created_at"] or now
        conn.execute(
            """
            INSERT OR IGNORE INTO deals (
                id, company_name, deal_name, stage, hindsight_bank_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                row["id"],
                row["company"],
                row["name"],
                stage_map.get(row["stage"] or "prospect", DealStage.LEAD.value),
                f"deal-{row['id']}",
                created_at,
                row["updated_at"] or created_at,
            ),
        )

    if "legacy_meetings" in tables:
        for row in conn.execute("SELECT * FROM legacy_meetings;").fetchall():
            raw_extraction = json.loads(row["approved_extraction"] or "{}")
            allowed = MeetingExtraction.model_fields
            extraction_payload = {
                key: value
                for key, value in raw_extraction.items()
                if key in allowed
            }
            extraction_payload.setdefault("summary", "")
            extraction = MeetingExtraction.model_validate(extraction_payload)

            old_meeting_id = row["id"]
            meeting_id = row["meeting_id"]
            meeting_date = row["created_at"] or now
            status = row["memory_status"] or MemorySyncStatus.PENDING.value
            if status not in {item.value for item in MemorySyncStatus}:
                status = MemorySyncStatus.PENDING.value
            approved_snapshot = ApprovedFactSnapshot(
                snapshot_version=1,
                approved_at=meeting_date,
                extraction=extraction,
                confirmed_facts=extraction.all_extracted_facts(),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO meetings (
                    id, deal_id, meeting_date, attendees_json, raw_transcript,
                    extracted_json, approved_json, approval_status,
                    memory_sync_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    old_meeting_id,
                    row["deal_id"],
                    meeting_date,
                    json.dumps(extraction.attendees),
                    row["transcript"] or "",
                    extraction.model_dump_json(),
                    approved_snapshot.model_dump_json(),
                    ApprovalStatus.APPROVED.value,
                    status,
                    meeting_date,
                    meeting_date,
                ),
            )

            if "legacy_commitments" not in tables:
                continue
            legacy_commitments = conn.execute(
                """
                SELECT * FROM legacy_commitments
                WHERE meeting_id = ?;
                """,
                (meeting_id,),
            ).fetchall()
            for item in legacy_commitments:
                due_date = item["due_date"]
                commitment_status = item["status"]
                if commitment_status == "done":
                    commitment_status = "completed"
                if commitment_status not in {
                    "open", "completed", "done", "cancelled", "unknown"
                }:
                    commitment_status = "unknown"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO commitments (
                        id, deal_id, meeting_id, description, owner, due_date,
                        status, evidence_quote, is_confirmed, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
                    """,
                    (
                        item["id"],
                        row["deal_id"],
                        old_meeting_id,
                        item["action"],
                        item["owner"],
                        due_date,
                        commitment_status,
                        item["evidence"] or "",
                        meeting_date,
                        meeting_date,
                    ),
                )

    if "legacy_briefings" in tables:
        for row in conn.execute("SELECT * FROM legacy_briefings;").fetchall():
            conn.execute(
                """
                INSERT OR IGNORE INTO briefing_history (
                    id, deal_id, briefing_markdown, generated_at
                ) VALUES (?, ?, ?, ?);
                """,
                (
                    row["id"],
                    row["deal_id"],
                    row["content"],
                    row["created_at"] or now,
                ),
            )

    conn.execute(
        "INSERT INTO legacy_migrations (name, completed_at) VALUES (?, ?);",
        (migration_name, utc_now().isoformat()),
    )


def _split_sql_statements(sql_script: str) -> list[str]:
    """Split a migration script into individual SQL statements safely."""
    statements: list[str] = []
    for chunk in sql_script.split(";"):
        lines = [
            line for line in chunk.splitlines() if not line.strip().startswith("--")
        ]
        cleaned = "\n".join(lines).strip()
        if cleaned:
            statements.append(cleaned)
    return statements


def get_applied_migrations(db_path: str | Path | None = None) -> list[dict[str, object]]:
    """Return applied schema migrations ordered by version."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT version, name, applied_at FROM schema_migrations ORDER BY version ASC;"
        ).fetchall()
        return [dict(row) for row in rows]


def get_db(db_path: str | Path | None = None):
    """Compatibility alias for the original UI's database context manager."""
    return get_connection(db_path)


def save_commitment(
    meeting_id: str,
    commitment_id: str,
    action: str,
    owner: str,
    due_date: str | None,
    status: str,
    evidence: str,
) -> None:
    """Persist a commitment through the legacy UI contract."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        meeting = conn.execute(
            """
            SELECT id, deal_id FROM meetings
            WHERE id = ? OR id LIKE ?
            ORDER BY created_at DESC
            LIMIT 1;
            """,
            (meeting_id, f"%_{meeting_id}"),
        ).fetchone()
        if meeting is None:
            raise ValueError(f"Meeting '{meeting_id}' does not exist.")
        conn.execute(
            """
            INSERT INTO commitments (
                id, deal_id, meeting_id, description, owner, due_date, status,
                evidence_quote, is_confirmed, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?);
            """,
            (
                commitment_id,
                meeting["deal_id"],
                meeting["id"],
                action,
                owner,
                due_date,
                status,
                evidence,
                now,
                now,
            ),
        )
