"""Pure UI helper functions for DealBrief AI (no Streamlit or backend DB/LLM imports)."""
import re
from typing import Any, Optional

STAGE_OPTIONS = [
    "prospect",
    "discovery",
    "proposal",
    "negotiation",
    "closed_won",
    "closed_lost",
]

FACT_STATUS_OPTIONS = ["confirmed", "inferred", "unknown", "contradicted"]

FACT_STATUS_DISPLAY = {
    "confirmed": "Confirmed",
    "inferred": "Inferred",
    "unknown": "Unconfirmed",
    "unconfirmed": "Unconfirmed",
    "contradicted": "Contradicted",
}

COMMITMENT_OWNER_OPTIONS = ["salesperson", "customer", "unknown"]
COMMITMENT_STATUS_OPTIONS = ["open", "done", "cancelled", "unknown"]

FACT_CATEGORIES = [
    ("customer_needs", "Customer Needs", "Stated goals and desired outcomes"),
    ("pain_points", "Pain Points", "Current challenges and bottlenecks"),
    ("requirements", "Requirements", "Technical, security, or SLA criteria"),
    ("objections", "Objections", "Concerns, blockers, or pushback"),
    ("competitors", "Competitors", "Alternative vendors or incumbent tools"),
    ("pricing_discussion", "Budget & Pricing", "Budget constraints, pricing, or commercial terms"),
    ("decisions", "Decisions", "Agreements or decisions reached"),
]

SAMPLE_DEMO_TRANSCRIPT = (
    "Sarah Chen (VP Engineering, Acme Corp): Thanks for joining today. We are evaluating "
    "solutions to replace our legacy support ticketing tool before Q2. Right now our mean time "
    "to resolution is 18 hours and customer escalations rose 35% last quarter.\n"
    "Alex Rivera (Account Executive): What are your non-negotiable requirements?\n"
    "Sarah Chen: We need SOC 2 Type II compliance, 99.9% uptime SLA, and native Slack integration. "
    "We also have a hard budget ceiling of $60,000 annually.\n"
    "Marcus Lee (IT Security): Our main concern is migration downtime—we cannot afford more than "
    "a 2-hour cutover window. We are also looking at CompetitorX, though their API rate limits "
    "seemed restrictive.\n"
    "Alex Rivera: Understood. I will send over our SOC 2 report and a zero-downtime migration "
    "checklist by Friday. Can you confirm if Marcus can join next Tuesday's technical deep dive?\n"
    "Sarah Chen: Yes, let's lock in Tuesday at 2 PM PT. Marcus will share our current webhook "
    "volume metrics before then."
)


def format_short_date(iso_str: Optional[str]) -> str:
    """Format an ISO timestamp into YYYY-MM-DD safely."""
    if not iso_str or not isinstance(iso_str, str):
        return "—"
    return iso_str[:10] if len(iso_str) >= 10 else iso_str


def normalize_fact_status(status: Optional[str]) -> str:
    """Normalize fact status to one of confirmed, inferred, unknown, contradicted."""
    if not status:
        return "unknown"
    cleaned = str(status).strip().lower()
    if cleaned in ("confirmed", "inferred", "unknown", "contradicted"):
        return cleaned
    if cleaned == "unconfirmed":
        return "unknown"
    return "unknown"


def get_fact_status_label(status: Optional[str]) -> str:
    """Return human-readable label for a fact status."""
    norm = normalize_fact_status(status)
    return FACT_STATUS_DISPLAY.get(norm, "Unconfirmed")


def validate_deal_input(name: str, company: str, stage: str = "prospect") -> tuple[bool, str]:
    """Validate new deal creation inputs."""
    clean_name = (name or "").strip()
    clean_company = (company or "").strip()
    if not clean_name:
        return False, "Deal name is required."
    if len(clean_name) < 2:
        return False, "Deal name must be at least 2 characters."
    if not clean_company:
        return False, "Company name is required."
    if len(clean_company) < 2:
        return False, "Company name must be at least 2 characters."
    if stage not in STAGE_OPTIONS:
        return False, f"Invalid stage '{stage}'. Choose one of: {', '.join(STAGE_OPTIONS)}."
    return True, ""


def validate_transcript_input(transcript: str) -> tuple[bool, str]:
    """Validate meeting transcript/notes input before calling workflow."""
    clean = (transcript or "").strip()
    if not clean:
        return False, "Please paste meeting notes or a transcript before extracting facts."
    if len(clean) < 10:
        return False, "Meeting notes are too short. Please provide at least a few words of context."
    return True, ""


def extract_open_commitments(
    meetings: list[dict[str, Any]],
    pending_commitments: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Collect deduplicated open commitments from DB pending list and approved meetings."""
    seen: set[tuple[str, str]] = set()
    results: list[dict[str, Any]] = []

    def _add(item: dict[str, Any], meeting_date: str = "—") -> None:
        action = (item.get("action") or "").strip()
        if not action:
            return
        status = (item.get("status") or "unknown").strip().lower()
        if status not in ("open", "unknown"):
            return
        owner = (item.get("owner") or "unknown").strip().lower()
        key = (action.lower(), owner)
        if key in seen:
            return
        seen.add(key)
        results.append(
            {
                "action": action,
                "owner": owner,
                "due_date": item.get("due_date") or "TBD",
                "status": status,
                "evidence": item.get("evidence") or "",
                "meeting_date": meeting_date,
            }
        )

    for com in pending_commitments or []:
        _add(com)

    for meeting in meetings or []:
        m_date = format_short_date(meeting.get("created_at"))
        extraction = meeting.get("approved_extraction") or {}
        for com in extraction.get("commitments") or []:
            _add(com, m_date)
        for com in extraction.get("follow_up_actions") or []:
            _add(com, m_date)

    return results


def extract_unresolved_questions(meetings: list[dict[str, Any]]) -> list[str]:
    """Collect unique unresolved questions / unknowns across approved meetings."""
    seen: set[str] = set()
    questions: list[str] = []
    for meeting in meetings or []:
        extraction = meeting.get("approved_extraction") or {}
        for item in extraction.get("unknowns") or []:
            text = str(item).strip()
            if text and text.lower() not in seen:
                seen.add(text.lower())
                questions.append(text)
    return questions


def get_deal_summary_metrics(
    deal: dict[str, Any],
    meetings: list[dict[str, Any]],
    pending_commitments: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Compute overview metrics for a deal card/row."""
    meeting_list = meetings or []
    last_date = "No meetings yet"
    if meeting_list:
        # meetings are ordered DESC by created_at in DB, but sort defensively
        dates = [m.get("created_at", "") for m in meeting_list if m.get("created_at")]
        if dates:
            last_date = format_short_date(max(dates))

    open_coms = extract_open_commitments(meeting_list, pending_commitments)
    failed_syncs = sum(1 for m in meeting_list if m.get("memory_status") == "failed")

    return {
        "deal_id": deal.get("id", ""),
        "name": deal.get("name", "Untitled Deal"),
        "company": deal.get("company", "Unknown Company"),
        "stage": (deal.get("stage") or "prospect").replace("_", " ").title(),
        "meeting_count": len(meeting_list),
        "last_meeting_date": last_date,
        "open_commitments_count": len(open_coms),
        "failed_sync_count": failed_syncs,
    }


def sanitize_error_message(error: Optional[str]) -> str:
    """Return a safe, user-friendly error message without secrets or stack traces."""
    if not error:
        return "An unexpected error occurred. Please try again."

    msg = str(error).strip()
    # Mask potential API keys or bearer tokens
    msg = re.sub(r"(sk-[A-Za-z0-9_\-]{8,})", "[REDACTED_KEY]", msg)
    msg = re.sub(r"(Bearer\s+[A-Za-z0-9_\-\.]{8,})", "Bearer [REDACTED]", msg, flags=re.IGNORECASE)

    # Strip traceback blocks if any leaked
    if "Traceback (most recent call last):" in msg:
        lines = [line.strip() for line in msg.splitlines() if line.strip()]
        msg = lines[-1] if lines else "An internal error occurred."

    lower = msg.lower()
    if "api_key" in lower or "api key" in lower or "unauthorized" in lower or "401" in lower:
        return "Provider authentication is not configured or invalid. Check your environment settings."
    if "timeout" in lower or "timed out" in lower:
        return "The request timed out while waiting for the AI service. Please retry."
    if "rate limit" in lower or "429" in lower:
        return "The AI service is temporarily rate-limited. Please wait a moment and retry."

    return msg[:300]


def build_followup_draft(
    deal: dict[str, Any],
    latest_meeting: Optional[dict[str, Any]] = None,
    briefing: Optional[dict[str, Any]] = None,
    tone: str = "professional",
) -> dict[str, str]:
    """Build an editable, evidence-grounded follow-up email draft (never sent automatically)."""
    deal_name = deal.get("name", "our upcoming collaboration")
    company = deal.get("company", "your team")

    extraction = (latest_meeting or {}).get("approved_extraction") or {}
    summary = extraction.get("summary") or (briefing or {}).get("summary") or ""
    participants = extraction.get("participants") or []
    recipient_name = "Team"
    for p in participants:
        if p.get("name"):
            recipient_name = p["name"].split()[0]
            break

    commitments = extraction.get("commitments") or (briefing or {}).get("commitments") or []
    sales_actions = [
        c for c in commitments if (c.get("owner") or "").lower() == "salesperson" and c.get("action")
    ]
    customer_actions = [
        c for c in commitments if (c.get("owner") or "").lower() == "customer" and c.get("action")
    ]
    unknowns = extraction.get("unknowns") or []

    greeting = f"Hi {recipient_name}," if tone != "executive" else f"Hello {recipient_name},"
    closing = "Best regards," if tone != "warm" else "Looking forward to speaking soon,"

    lines = [greeting, ""]
    if summary:
        lines.append(f"Thank you for taking the time to meet regarding {deal_name} at {company}. Here is a brief recap of what we covered:")
        lines.append(f"- {summary}")
    else:
        lines.append(f"Thank you for connecting with us regarding {deal_name} at {company}.")

    if sales_actions:
        lines.append("")
        lines.append("Our next steps:")
        for item in sales_actions:
            due = f" (by {item['due_date']})" if item.get("due_date") else ""
            lines.append(f"- {item['action']}{due}")

    if customer_actions:
        lines.append("")
        lines.append(f"Items from {company}:")
        for item in customer_actions:
            due = f" (by {item['due_date']})" if item.get("due_date") else ""
            lines.append(f"- {item['action']}{due}")

    if unknowns:
        lines.append("")
        lines.append("Open questions to align on before our next call:")
        for q in unknowns[:3]:
            lines.append(f"- {q}")

    lines.extend(["", "Please let me know if anything above needs adjustment or if you would like to add anything ahead of our next conversation.", "", closing, "[Your Name]"])

    subject = f"Follow-up: {deal_name} ({company})"
    return {"subject": subject, "body": "\n".join(lines)}
