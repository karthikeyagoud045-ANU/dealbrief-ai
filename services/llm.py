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


# Export OpenRouter functions as primary API
extract_meeting = _openrouter_extract_meeting
generate_brief = _openrouter_generate_brief
generate_followup_draft = generate_followup_draft
get_model_config = get_model_config  # Keep existing