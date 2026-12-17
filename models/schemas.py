"""Pydantic models for DealBrief AI - owned by Pranay"""
from typing import Optional, Literal
from pydantic import BaseModel, Field
from datetime import datetime
from uuid import uuid4


class Participant(BaseModel):
    name: str
    role: Optional[str] = None
    company: Optional[str] = None


class Fact(BaseModel):
    text: str
    evidence: str
    status: Literal["confirmed", "inferred", "unknown"] = "unknown"
    confidence: Optional[float] = None


class Commitment(BaseModel):
    action: str
    owner: Literal["salesperson", "customer", "unknown"] = "unknown"
    due_date: Optional[str] = None
    status: Literal["open", "done", "cancelled", "unknown"] = "unknown"
    evidence: str


class MeetingExtraction(BaseModel):
    """Structured extraction from LLM - validated before approval"""
    summary: str
    participants: list[Participant] = Field(default_factory=list)
    customer_needs: list[Fact] = Field(default_factory=list)
    pain_points: list[Fact] = Field(default_factory=list)
    requirements: list[Fact] = Field(default_factory=list)
    objections: list[Fact] = Field(default_factory=list)
    competitors: list[Fact] = Field(default_factory=list)
    pricing_discussion: list[Fact] = Field(default_factory=list)
    decisions: list[Fact] = Field(default_factory=list)
    commitments: list[Commitment] = Field(default_factory=list)
    follow_up_actions: list[Commitment] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)


class MeetingRecord(BaseModel):
    """Persisted meeting record with approved facts"""
    id: str
    deal_id: str
    meeting_id: str
    transcript: str
    approved_extraction: dict
    created_at: str
    memory_status: Literal["synced", "pending", "failed"] = "pending"


class MemoryEvidence(BaseModel):
    """Normalized evidence from Hindsight Recall"""
    source: str
    fact: str
    meeting_id: str
    evidence: str
    timestamp: Optional[str] = None


class MeetingBrief(BaseModel):
    """Briefing for next meeting"""
    summary: str
    key_points: list[Fact] = Field(default_factory=list)
    objections: list[Fact] = Field(default_factory=list)
    competitors: list[Fact] = Field(default_factory=list)
    commitments: list[Commitment] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    memory_insight: Optional[str] = None


class Deal(BaseModel):
    """Deal record"""
    id: str
    name: str
    company: str
    stage: Optional[str] = "prospect"
    created_at: str
    updated_at: Optional[str] = None


class DealCreate(BaseModel):
    """Input for creating a deal"""
    name: str
    company: str
    stage: Optional[str] = "prospect"


def generate_id() -> str:
    return str(uuid4())


def now_iso() -> str:
    return datetime.utcnow().isoformat()