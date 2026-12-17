"""OpenRouter/MiMo LLM adapter - owned by Dumbledor"""
import os
import time
from typing import Optional, Dict, Any

from services.llm_openrouter import (
    DEFAULT_OPENROUTER_BASE_URL,
    DEFAULT_OPENROUTER_MODEL,
    Deal,
    FollowupDraft,
    LLMAuthenticationError,
    LLMConfig,
    LLMConfigurationError,
    LLMEmptyResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMService,
    LLMTimeoutError,
    LLMValidationError,
    Meeting,
    MeetingBrief,
    MeetingExtraction,
    MemoryEvidence,
    OpenRouterClient,
    extract_meeting as _openrouter_extract_meeting,
    generate_brief as _openrouter_generate_brief,
    generate_followup_draft,
)

# Configure OpenRouter client
_openai_client = None


def _get_client():
    """Lazily initialize OpenAI-compatible client for OpenRouter"""
    global _openai_client
    if _openai_client is None:
        try:
            from openai import OpenAI
            api_key = os.getenv("OPENROUTER_API_KEY")
            base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
            model = os.getenv("OPENROUTER_MODEL", "xiaomi/mimo-v2.6-flash")

            if not api_key:
                raise ValueError("OPENROUTER_API_KEY not set")

            _openai_client = OpenAI(
                api_key=api_key,
                base_url=base_url
            )
        except ImportError:
            raise
    return _openai_client


_ORIGINAL_GET_CLIENT = _get_client


def get_model_config() -> dict:
    """Get model configuration"""
    return {
        "model": os.getenv("OPENROUTER_MODEL", "xiaomi/mimo-v2.6-flash"),
        "base_url": os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        "api_key_set": bool(os.getenv("OPENROUTER_API_KEY"))
    }


def extract_meeting(transcript: str, deal_context: dict) -> dict:
    """
    Extract structured facts from a meeting transcript.

    Returns MeetingExtraction as dict after Pydantic validation.
    """
    from models.schemas import MeetingExtraction
    import json

    client = _get_client()
    model = os.getenv("OPENROUTER_MODEL", "xiaomi/mimo-v2.6-flash")

    # Build the extraction prompt
    prompt = _build_extraction_prompt(transcript, deal_context)

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a sales meeting analyst. Extract structured facts from the transcript."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=4000,
            timeout=60
        )

        content = response.choices[0].message.content

        # Try to parse JSON from markdown if needed
        if "```json" in content:
            json_str = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            json_str = content.split("```")[1]
        else:
            json_str = content

        # Parse and validate with Pydantic
        data = json.loads(json_str)
        extraction = MeetingExtraction(**data)
        return extraction.model_dump()

    except Exception as e:
        raise LLMError(f"Extraction failed: {str(e)}")


def generate_brief(deal: dict, current_context: str, memories: list, pending_commitments: list) -> dict:
    """
    Generate a briefing for the next meeting.

    Returns MeetingBrief as dict after validation.
    """
    from models.schemas import MeetingBrief
    import json

    client = _get_client()
    model = os.getenv("OPENROUTER_MODEL", "xiaomi/mimo-v2.6-flash")

    prompt = _build_briefing_prompt(deal, current_context, memories, pending_commitments)

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a sales meeting briefing assistant. Generate evidence-based briefing."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=2000,
            timeout=60
        )

        content = response.choices[0].message.content

        # Parse JSON
        if "```json" in content:
            json_str = content.split("```json")[1].split("```")[0]
        elif content.strip().startswith("{"):
            json_str = content
        else:
            # Try to extract JSON
            import re
            match = re.search(r'\{[\s\S]*\}', content)
            if match:
                json_str = match.group(0)
            else:
                json_str = content

        data = json.loads(json_str)
        briefing = MeetingBrief(**data)
        return briefing.model_dump()

    except Exception as e:
        raise LLMError(f"Briefing generation failed: {str(e)}")


def _build_extraction_prompt(transcript: str, deal_context: dict) -> str:
    """Build the extraction prompt with transcript"""
    return f"""
Analyze this sales meeting transcript and extract structured facts.

DEAL CONTEXT:
- Company: {deal_context.get('company', 'Unknown')}
- Deal Name: {deal_context.get('name', 'Unknown')}
- Deal Stage: {deal_context.get('stage', 'prospect')}

TRANSCRIPT:
{transcript}

EXTRACT:
1. Summary of the meeting
2. List of participants with roles
3. Customer needs (with evidence quote)
4. Pain points (with evidence quote)
5. Requirements (with evidence quote)
6. Objections (with evidence quote)
7. Competitors mentioned (with evidence quote)
8. Pricing discussion (with evidence quote)
9. Decisions made (with evidence quote)
10. Commitments (action, owner, due date if any, status, evidence)
11. Follow-up actions (action, owner, due date if any, status, evidence)
12. Unknowns mentioned in the transcript

Format as JSON matching the MeetingExtraction schema.
Mark facts as 'confirmed' if directly stated, 'inferred' if deducible, 'unknown' if unclear.
Always include evidence quotes.
"""


def _build_briefing_prompt(deal: dict, current_context: str, memories: list, pending_commitments: list) -> str:
    """Build the briefing prompt"""
    memories_str = json.dumps(memories, indent=2) if memories else "[]"
    commitments_str = json.dumps(pending_commitments, indent=2) if pending_commitments else "[]"

    return f"""
Generate a briefing for a sales meeting.

DEAL:
- Company: {deal.get('company', 'Unknown')}
- Deal Name: {deal.get('name', 'Unknown')}
- Deal Stage: {deal.get('stage', 'prospect')}

CURRENT CONTEXT:
{current_context}

HISTORICAL MEMORIES FROM HINDSIGHT:
{memories_str}

OPEN COMMITMENTS:
{commitments_str}

Generate a briefing that:
1. Summarizes key points from memories
2. Notes open commitments and due dates
3. Lists potential objections to prepare for
4. Identifies competitive talking points
5. Notes evidence sources from memories

If no memories found, state clearly: "No historical memory found for this deal."
Format as JSON matching the MeetingBrief schema.
"""


import json


class LLMError(Exception):
    """Raised when LLM operations fail"""
    pass


class RateLimitError(Exception):
    """Raised when rate limited"""
    pass


class TimeoutError(Exception):
    """Raised when request times out"""
    pass


_legacy_extract_meeting = extract_meeting
_legacy_generate_brief = generate_brief
extract_meeting_openrouter = _openrouter_extract_meeting
generate_brief_openrouter = _openrouter_generate_brief


def extract_meeting(transcript, deal_context=None, *, service=None):
    """Keep the original dict API while exposing the typed provider service."""
    if service is not None or _get_client is _ORIGINAL_GET_CLIENT:
        return _openrouter_extract_meeting(
            transcript,
            deal_context,
            service=service,
        )
    return _legacy_extract_meeting(transcript, deal_context or {})


def generate_brief(
    deal,
    memories_or_context=None,
    meetings_or_memories=None,
    pending_commitments=None,
    *,
    memories=None,
    meetings=None,
    current_context=None,
    service=None,
):
    """Keep the original briefing API and route injected services to the typed API."""
    if service is not None or _get_client is _ORIGINAL_GET_CLIENT:
        return _openrouter_generate_brief(
            deal,
            memories_or_context,
            meetings_or_memories,
            pending_commitments,
            memories=memories,
            meetings=meetings,
            current_context=current_context,
            service=service,
        )
    return _legacy_generate_brief(
        deal,
        current_context if current_context is not None else memories_or_context,
        memories if memories is not None else meetings_or_memories,
        pending_commitments,
    )