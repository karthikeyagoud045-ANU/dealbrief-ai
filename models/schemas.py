"""Pydantic schemas and domain models for DealBrief AI."""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CompatModel(BaseModel):
    """Provide mapping access for the original UI while retaining typed models."""

    def __getitem__(self, key: str):
        aliases = {
            "name": "deal_name",
            "company": "company_name",
            "action": "description",
            "evidence": "evidence_quote",
            "transcript": "raw_transcript",
            "meeting_id": "id",
        }
        if key == "meeting_id" and isinstance(self, Meeting):
            return self.meeting_id
        if key == "meeting_id" and hasattr(self, "meeting_id"):
            return getattr(self, "meeting_id")
        attribute = key
        if not hasattr(self, key) and hasattr(self, aliases.get(key, key)):
            attribute = aliases[key]
        if key == "approved_extraction" and isinstance(self, Meeting):
            extraction = (
                self.approved_json.extraction
                if self.approved_json is not None
                else self.extracted_json
            )
            return extraction.model_dump()
        if key == "memory_status" and isinstance(self, Meeting):
            return self.memory_sync_status
        if key == "stage" and isinstance(self, Deal):
            return "prospect" if self.stage == DealStage.LEAD else self.stage
        if not hasattr(self, attribute):
            raise KeyError(key)
        return getattr(self, attribute)

    def get(self, key: str, default=None):
        try:
            return self[key]
        except KeyError:
            return default


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def normalize_utc_datetime(value: datetime | str) -> datetime:
    """Parse or normalize a datetime into timezone-aware UTC."""
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise TypeError(f"Expected datetime or ISO string, got {type(value).__name__}")

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _strip_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


class DealStage(str, Enum):
    """Supported pipeline stages for a deal."""

    LEAD = "lead"
    DISCOVERY = "discovery"
    PROPOSAL = "proposal"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"


class ApprovalStatus(str, Enum):
    """Approval state of a meeting's extracted facts."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class MemorySyncStatus(str, Enum):
    """Sync state between local SQLite system of record and Hindsight memory."""

    PENDING = "pending"
    SYNCED = "synced"
    FAILED = "failed"


class FactStatus(str, Enum):
    """Epistemic status for extracted facts (never silently promote inferred -> confirmed)."""

    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNCONFIRMED = "unconfirmed"
    CONTRADICTED = "contradicted"
    UNKNOWN = "unknown"


class CommitmentStatus(str, Enum):
    """Lifecycle status of an action item / commitment."""

    OPEN = "open"
    COMPLETED = "completed"
    DONE = "done"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class StakeholderSentiment(str, Enum):
    """Observed sentiment for a stakeholder/participant in a deal."""

    POSITIVE = "positive"
    NEUTRAL = "neutral"
    SKEPTICAL = "skeptical"
    BLOCKER = "blocker"
    UNKNOWN = "unknown"


class Stakeholder(CompatModel):
    """Stakeholder or meeting participant (no personal contact PII)."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    name: str
    role: str = "unknown"
    company: str | None = None
    organization: str | None = None
    sentiment: StakeholderSentiment = StakeholderSentiment.UNKNOWN
    notes: str | None = None
    status: FactStatus = FactStatus.CONFIRMED
    evidence: str = ""

    @field_validator("name", "role")
    @classmethod
    def validate_required_text(cls, value: str, info) -> str:
        return _strip_non_empty(value, info.field_name)


# Contract alias matching docs/INTEGRATION_CONTRACTS.md and prompts/05_PRANAY_DATA.md
Participant = Stakeholder


class Fact(CompatModel):
    """Shared contract Fact carrying text, evidence quote, status, and optional confidence."""

    model_config = ConfigDict(extra="forbid")

    text: str
    evidence: str
    status: FactStatus = FactStatus.INFERRED
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    category: str = "general"
    source: str | None = None

    @field_validator("text", "evidence", "category")
    @classmethod
    def validate_required_text(cls, value: str, info) -> str:
        return _strip_non_empty(value, info.field_name)


class ExtractedFact(CompatModel):
    """Structured fact extracted from a meeting transcript with verbatim evidence quote."""

    model_config = ConfigDict(extra="forbid")

    category: str = "general"
    summary: str
    evidence_quote: str
    status: FactStatus = FactStatus.INFERRED
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("category", "summary", "evidence_quote")
    @classmethod
    def validate_non_empty_strings(cls, value: str, info) -> str:
        return _strip_non_empty(value, info.field_name)

    def to_contract_fact(self, *, confirmed: bool = False) -> Fact:
        """Convert to shared integration-contract Fact without silently upgrading inferred facts."""
        return Fact(
            text=self.summary,
            evidence=self.evidence_quote,
            status=FactStatus.CONFIRMED if confirmed else self.status,
            confidence=self.confidence,
            category=self.category,
        )


class ExtractedCommitment(CompatModel):
    """Commitment or action item produced by LLM extraction.

    Accepts both Master Prompt 05 (`description`, `evidence_quote`) and
    INTEGRATION_CONTRACTS (`action`, `evidence`) field names seamlessly.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str | None = None
    description: str = Field(default="", alias="action")
    owner: str = "unknown"
    owner_name: str | None = None
    due_date: date | str | None = None
    status: CommitmentStatus = CommitmentStatus.OPEN
    certainty: FactStatus = FactStatus.CONFIRMED
    evidence_quote: str = Field(default="", alias="evidence")

    @model_validator(mode="before")
    @classmethod
    def normalize_contract_aliases(cls, data: object) -> object:
        if isinstance(data, dict):
            normalized = dict(data)
            if "description" not in normalized and "action" in normalized:
                normalized["description"] = normalized.pop("action")
            if "evidence_quote" not in normalized and "evidence" in normalized:
                normalized["evidence_quote"] = normalized.pop("evidence")
            return normalized
        return data

    @field_validator("description", "owner", "evidence_quote")
    @classmethod
    def validate_required_text(cls, value: str, info) -> str:
        return _strip_non_empty(value, info.field_name)

    @property
    def action(self) -> str:
        return self.description

    @property
    def evidence(self) -> str:
        return self.evidence_quote


class MeetingExtraction(CompatModel):
    """Structured extraction output produced from a meeting transcript.

    Supports both Master Prompt 05 fields and INTEGRATION_CONTRACTS fields.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = ""
    company_context: list[Fact] = Field(default_factory=list)
    participants: list[Participant] = Field(default_factory=list)
    customer_needs: list[Fact] = Field(default_factory=list)
    pain_points: list[Fact] = Field(default_factory=list)
    requirements: list[Fact] = Field(default_factory=list)
    objections: list[Fact] = Field(default_factory=list)
    competitors: list[Fact] = Field(default_factory=list)
    pricing_discussion: list[Fact] = Field(default_factory=list)
    needs: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    decisions: list[str | Fact] = Field(default_factory=list)
    facts: list[ExtractedFact] = Field(default_factory=list)
    stakeholders: list[Stakeholder] = Field(default_factory=list)
    attendees: list[str] = Field(default_factory=list)
    commitments: list[ExtractedCommitment] = Field(default_factory=list)
    follow_up_actions: list[ExtractedCommitment] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    recommended_stage: DealStage | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_commitments(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        for field_name in ("commitments", "follow_up_actions"):
            values = normalized.get(field_name)
            if isinstance(values, list):
                normalized[field_name] = []
                for item in values:
                    if isinstance(item, BaseModel):
                        item_data = item.model_dump()
                        item_data = {
                            key: value
                            for key, value in item_data.items()
                            if key in ExtractedCommitment.model_fields
                        }
                        normalized[field_name].append(item_data)
                    else:
                        normalized[field_name].append(item)
        return normalized

    def all_commitments(self) -> list[ExtractedCommitment]:
        """Return combined commitments and follow_up_actions."""
        return [*self.commitments, *self.follow_up_actions]

    def all_stakeholders(self) -> list[Stakeholder]:
        """Return combined stakeholders and participants."""
        return [*self.stakeholders, *self.participants]

    def all_extracted_facts(self) -> list[ExtractedFact]:
        """Collect all structured facts across Master Prompt 05 and contract categories."""
        collected: list[ExtractedFact] = list(self.facts)
        category_lists: list[tuple[str, list[Fact]]] = [
            ("company_context", self.company_context),
            ("customer_need", self.customer_needs),
            ("pain_point", self.pain_points),
            ("requirement", self.requirements),
            ("objection", self.objections),
            ("competitor", self.competitors),
            ("pricing", self.pricing_discussion),
        ]
        for category_name, items in category_lists:
            for item in items:
                collected.append(
                    ExtractedFact(
                        category=item.category if item.category != "general" else category_name,
                        summary=item.text,
                        evidence_quote=item.evidence,
                        status=item.status,
                        confidence=item.confidence,
                    )
                )
        for dec in self.decisions:
            if isinstance(dec, Fact):
                collected.append(
                    ExtractedFact(
                        category="decision",
                        summary=dec.text,
                        evidence_quote=dec.evidence,
                        status=dec.status,
                        confidence=dec.confidence,
                    )
                )
        return collected


class ApprovedFactSnapshot(CompatModel):
    """Auditable snapshot created only when a user explicitly approves extraction."""

    model_config = ConfigDict(extra="forbid")

    snapshot_version: int = Field(default=1, ge=1)
    approved_at: datetime
    approved_by: str | None = None
    extraction: MeetingExtraction
    confirmed_facts: list[ExtractedFact] = Field(default_factory=list)

    @field_validator("approved_at", mode="before")
    @classmethod
    def validate_approved_at(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)


class DealCreate(CompatModel):
    """Input payload for creating a new deal."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    company_name: str
    deal_name: str
    stage: DealStage = DealStage.LEAD
    owner_name: str | None = None
    estimated_value: float | None = Field(default=None, ge=0.0)
    currency: str | None = None
    hindsight_bank_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_names(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "deal_name" not in normalized and "name" in normalized:
            normalized["deal_name"] = normalized.pop("name")
        if "company_name" not in normalized and "company" in normalized:
            normalized["company_name"] = normalized.pop("company")
        if normalized.get("stage") == "prospect":
            normalized["stage"] = DealStage.LEAD
        return normalized

    @field_validator("company_name", "deal_name")
    @classmethod
    def validate_required_names(cls, value: str, info) -> str:
        return _strip_non_empty(value, info.field_name)

    @field_validator("owner_name")
    @classmethod
    def validate_optional_owner(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO 4217 code (e.g. USD)")
        return cleaned


class DealUpdate(CompatModel):
    """Partial update payload for an existing deal."""

    model_config = ConfigDict(extra="forbid")

    company_name: str | None = None
    deal_name: str | None = None
    stage: DealStage | None = None
    owner_name: str | None = None
    estimated_value: float | None = Field(default=None, ge=0.0)
    currency: str | None = None

    @field_validator("company_name", "deal_name")
    @classmethod
    def validate_optional_names(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, info.field_name)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO 4217 code (e.g. USD)")
        return cleaned


class Deal(CompatModel):
    """Persisted Deal record."""

    model_config = ConfigDict(extra="forbid")

    id: str
    company_name: str
    deal_name: str
    stage: DealStage
    owner_name: str | None = None
    estimated_value: float | None = Field(default=None, ge=0.0)
    currency: str | None = None
    hindsight_bank_id: str
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def validate_timestamps(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)


class Meeting(CompatModel):
    """Persisted Meeting record with separated raw vs. approved extraction."""

    model_config = ConfigDict(extra="forbid")

    id: str
    deal_id: str
    meeting_date: datetime
    title: str | None = None
    attendees: list[str] = Field(default_factory=list)
    raw_transcript: str
    extracted_json: MeetingExtraction
    approved_json: ApprovedFactSnapshot | None = None
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    memory_sync_status: MemorySyncStatus = MemorySyncStatus.PENDING
    memory_sync_error: str | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("meeting_date", "created_at", "updated_at", mode="before")
    @classmethod
    def validate_datetimes(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)

    @property
    def memory_status(self) -> MemorySyncStatus:
        """Alias matching INTEGRATION_CONTRACTS.md `memory_status`."""
        return self.memory_sync_status

    @property
    def meeting_id(self) -> str:
        prefix = f"{self.deal_id}_"
        return self.id[len(prefix) :] if self.id.startswith(prefix) else self.id

    @property
    def is_approved(self) -> bool:
        """Return True only when an explicit approval snapshot is recorded."""
        return (
            self.approval_status == ApprovalStatus.APPROVED
            and self.approved_json is not None
        )

    @property
    def confirmed_facts(self) -> list[ExtractedFact]:
        """Return confirmed facts only when explicitly approved; never expose unapproved facts."""
        if not self.is_approved or self.approved_json is None:
            return []
        return list(self.approved_json.confirmed_facts)


# Contract alias matching docs/INTEGRATION_CONTRACTS.md and prompts/05_PRANAY_DATA.md
MeetingRecord = Meeting


class Commitment(CompatModel):
    """Persisted action item / commitment tied to a deal and meeting."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(default_factory=lambda: str(uuid4()))
    deal_id: str = ""
    meeting_id: str = ""
    description: str = Field(default="", alias="action")
    owner: str = "unknown"
    due_date: date | str | None = None
    status: CommitmentStatus = CommitmentStatus.OPEN
    evidence_quote: str = Field(default="", alias="evidence")
    is_confirmed: bool = False
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_fields(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "description" not in normalized and "action" in normalized:
            normalized["description"] = normalized.pop("action")
        if "evidence_quote" not in normalized and "evidence" in normalized:
            normalized["evidence_quote"] = normalized.pop("evidence")
        return normalized

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def validate_datetimes(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)

    @property
    def action(self) -> str:
        return self.description

    @property
    def evidence(self) -> str:
        return self.evidence_quote


class MeetingBrief(CompatModel):
    """Structured next-meeting briefing payload per INTEGRATION_CONTRACTS.md."""

    model_config = ConfigDict(extra="forbid")

    deal_id: str | None = None
    summary: str
    key_facts: list[Fact] = Field(default_factory=list)
    key_points: list[Fact] = Field(default_factory=list)
    objections: list[Fact] = Field(default_factory=list)
    competitors: list[Fact] = Field(default_factory=list)
    commitments: list[Commitment] = Field(default_factory=list)
    memory_insight: str | None = None
    open_commitments: list[Commitment] = Field(default_factory=list)
    risks_or_unknowns: list[str] = Field(default_factory=list)
    recommended_questions: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=utc_now)

    @field_validator("summary")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        return _strip_non_empty(value, "summary")

    @field_validator("generated_at", mode="before")
    @classmethod
    def validate_generated_at(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)


class BriefingRecord(CompatModel):
    """Persisted executive briefing history entry."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: str(uuid4()))
    deal_id: str
    briefing_markdown: str
    source_meeting_ids: list[str] = Field(default_factory=list)
    confirmed_only: bool = True
    generated_at: datetime = Field(default_factory=utc_now)

    @field_validator("briefing_markdown")
    @classmethod
    def validate_markdown(cls, value: str) -> str:
        return _strip_non_empty(value, "briefing_markdown")

    @field_validator("generated_at", mode="before")
    @classmethod
    def validate_generated_at(cls, value: datetime | str) -> datetime:
        return normalize_utc_datetime(value)


class ConfirmedDealFacts(CompatModel):
    """Confirmed-only read model for downstream briefing and Hindsight sync."""

    model_config = ConfigDict(extra="forbid")

    deal: Deal
    approved_meetings_count: int = 0
    unapproved_meetings_count: int = 0
    confirmed_facts: list[ExtractedFact] = Field(default_factory=list)
    confirmed_commitments: list[Commitment] = Field(default_factory=list)
    stakeholders: list[Stakeholder] = Field(default_factory=list)


__all__ = [
    "ApprovalStatus",
    "ApprovedFactSnapshot",
    "BriefingRecord",
    "Commitment",
    "CommitmentStatus",
    "ConfirmedDealFacts",
    "Deal",
    "DealCreate",
    "DealStage",
    "DealUpdate",
    "ExtractedCommitment",
    "ExtractedFact",
    "Fact",
    "FactStatus",
    "Meeting",
    "MeetingBrief",
    "MeetingExtraction",
    "MeetingRecord",
    "MemoryEvidence",
    "MemorySyncStatus",
    "Participant",
    "Stakeholder",
    "StakeholderSentiment",
    "generate_id",
    "now_iso",
    "normalize_utc_datetime",
    "utc_now",
]


class MemoryEvidence(CompatModel):
    """Normalized Hindsight evidence model retained for the original UI contract."""

    source: str
    fact: str
    meeting_id: str
    evidence: str
    timestamp: str | None = None


def generate_id() -> str:
    return str(uuid4())


def now_iso() -> str:
    return utc_now().isoformat()
