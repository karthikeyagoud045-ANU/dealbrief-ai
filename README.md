# DealBrief AI — Six-person team kit

This pack organizes a five-hour MVP build for DealBrief AI: a sales meeting intelligence agent that extracts verified deal facts, stores approved meeting experiences in Hindsight, recalls relevant history, and prepares evidence-grounded meeting briefs.

## Product scope

**MVP:** create a deal → paste meeting notes → extract structured facts → human review/approve → retain approved meeting in Hindsight → ask for a next-meeting brief → show retrieved memory evidence.

**Out of scope for the five-hour MVP:** live call recording, PSTN telephony, CRM/calendar integrations, autonomous email sending, multi-agent frameworks, Kubernetes, and production multi-tenant billing.

## Team

| Person | Ownership | Branch |
|---|---|---|
| Karthikeya | Workflow orchestration, integration, Hindsight adapter | `feat/workflow-karthikeya` |
| dhar | Hindsight memory | `feat/memory-dhar` |
| Dumbledor | MiMo/OpenRouter LLM and prompts | `feat/llm-dumbledor` |
| Nishitha(J) | Streamlit UI | `feat/ui-nishitha` |
| Pranay(Pandu) | Deal data, schemas and SQLite | `feat/data-pranay` |
| Influencer | QA, evaluation data, CI and demo | `feat/qa-influencer` |

Names above are display names from the supplied team screenshot. GitHub invitations require each person's actual GitHub username.

## How to use this pack

1. Create or open the `dealbrief-ai` repository.
2. Copy `docs/`, `prompts/`, and `.github/` into the repository. Review before replacing existing files.
3. Give every member their prompt from `prompts/`.
4. Agree the shared contracts in `docs/INTEGRATION_CONTRACTS.md` before parallel coding.
5. Each member works only on their assigned files and branch, pushes, and opens a PR to `main`.

## Local setup (recommended MVP stack)

Use Python 3.11+, Streamlit, OpenRouter's OpenAI-compatible API, `hindsight-client`, Pydantic, SQLite and pytest. Keep the MVP as one Streamlit app plus a service layer; introduce FastAPI/PostgreSQL only after the working memory loop is demonstrated or if the event requires a separate API.

The normalized SQLite data layer migrates databases created by the original UI schema on startup and keeps compatibility adapters for its positional deal/meeting APIs. The seeded `data/sample_meetings.json` contains both the normalized `deals` collection and the original UI's `fictional_companies` fixture.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

The repository's real `requirements.txt`, `.env.example`, and app entry point should be created/verified by the team. Never commit `.env` or real customer data.

## Quick Demo

```bash
# Install dependencies
pip install -r requirements.txt

# Set API key (optional for demo, required for Hindsight integration)
export OPENROUTER_API_KEY="your-key"
export HINDSIGHT_API_KEY="your-key"  # For real memory retention

# Run tests
python3 -m pytest tests/test_workflow.py -v

# Start the app
streamlit run app.py
```

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Streamlit UI (app.py)                   │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────────┐
│              Workflow Orchestration (services/workflow.py)  │
│  - analyze_meeting()  → LLM extraction                      │
│  - approve_and_save_meeting() → DB + Hindsight retention    │
│  - prepare_brief() → Recall + Briefing generation          │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┴───────────────┐
        ▼                               ▼
┌───────┴───────┐             ┌────────┴────────┐
│  LLM Adapter  │             │  Memory Adapter │
│  (services/llm.py)        │  (services/memory.py)│
│  - extract_meeting()       │  - ensure_deal_bank()  │
│  - generate_brief()        │  - retain_approved_meeting()│
│  - get_health()            │  - recall_deal()       │
└───────┬───────┘             └────────┬────────┘
        │                                │
        ▼                                ▼
┌───────┴───────┐              ┌─────────┴─────────┐
│   OpenRouter  │              │   Hindsight Cloud │
│   (LLM)       │              │   (Memory Bank/Deal)│
└───────────────┘              └───────────────────┘
```

## Memory Model

- **One bank per deal**: Each deal has an isolated memory bank derived from its UUID
- **Bank ID derivation**: `deal-bank-{deal_id}` (never exposed to UI)
- **Retention**: Only after human approval, structured content with status (confirmed/inferred/unconfirmed)
- **Recall**: Used during briefing generation, bounded token budget (default 1200 tokens)

## Documentation

- `docs/INTEGRATION_CONTRACTS.md` - Service contracts and data schemas
- `docs/INTEGRATION_STATUS.md` - Component completion status
- `docs/MEMORY_DESIGN.md` - Hindsight SDK integration details
- `models/schemas.py` - Pydantic validation models
- `docs/DATA_MODEL.md` - normalized persistence and legacy migration details
- `docs/LLM_DESIGN.md` - OpenRouter adapter configuration, safety, and validation

## Tests

Run the full integration test suite:

```bash
python3 -m pytest tests/test_workflow.py -v
```

All 9 tests pass, covering:
- Unknown deal rejection
- Empty transcript handling
- Memory retention and recall
- Duplicate prevention
- Failed retain handling
- End-to-end workflow
