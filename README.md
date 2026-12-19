# DealBrief AI

**Sales meeting intelligence agent** — extracts verified deal facts from transcripts, stores approved meetings in per-deal Hindsight memory banks, recalls relevant history, and prepares evidence-grounded briefings.

---

## Quick Start

```bash
cd dealbrief-ai
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

Open **http://localhost:8501** — no login required.

---

## Configuration

Edit `.env` with your keys:

```bash
# Required for LLM extraction/briefing
OPENROUTER_API_KEY=your-openrouter-api-key-here
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=xiaomi/mimo-v2.6-flash

# Optional: for real Hindsight memory retention (works offline in demo mode)
HINDSIGHT_API_KEY=your-hindsight-key
HINDSIGHT_BASE_URL=https://api.hindsight.dev
```

---

## Usage Walkthrough

### 1. Create a Deal (Overview page)
| Field | Example |
|-------|---------|
| Deal Name | `Acme Renewal` |
| Company | `Acme Corp` |
| Stage | `discovery` / `proposal` / `negotiation` / `closed_won` / `closed_lost` |

### 2. Extract Facts from Meeting (Meetings page)
- Select a deal from the sidebar
- Paste a transcript:
  ```
  Alice (Acme): Thanks for meeting. We're reviewing our contract up for renewal in Q3.
  Bob (Us): Understood. What's driving the review?
  Alice: Budget pressure — need 15% cost reduction. Also want dedicated support.
  Bob: We can explore a volume discount. Dedicated support requires enterprise tier.
  Alice: Timeline? We need decision by June 15.
  Bob: I'll send revised proposal by June 1.
  ```
- Click **"Extract Facts"** — LLM returns structured facts tagged:
  - ✅ **Confirmed** — explicitly stated
  - 🔍 **Inferred** — reasonable deduction
  - ❓ **Unconfirmed** — mentioned but unverified
- Click **"Approve & Save"** — writes to SQLite + Hindsight memory bank (isolated per deal)

### 3. Prepare Meeting Brief (Prepare Brief page)
- Enter context: `Q3 renewal negotiation, budget pressure`
- Click **"Generate Brief"** — recalls relevant memories, commitments, stakeholders
- Output includes:
  - Retrieved memories with citations
  - Key deal points
  - Open commitments
  - Memory insights

### 4. Generate Follow-up Draft (Follow-up Draft page)
- Enter context → get a ready-to-send email draft based on meeting outcomes

---

## Project Structure

```
dealbrief-ai/
├── app.py                      # Streamlit entry point
├── requirements.txt            # Dependencies
├── .env.example               # Env template
├── data/                      # SQLite DB, sample data
├── models/schemas.py          # Pydantic models
├── database/db.py             # SQLite persistence
├── services/
│   ├── deals.py               # Deal CRUD
│   ├── workflow.py            # Orchestration: analyze/approve/brief
│   ├── llm.py                 # OpenRouter adapter
│   └── memory.py              # Hindsight adapter
├── ui/
│   ├── views.py               # Page views
│   ├── components.py          # Reusable components
│   └── helpers.py             # Validation, formatting
├── tests/
│   └── test_workflow.py       # Integration tests
└── evaluation/
    └── run_eval.py            # Offline eval harness
```

---

## Commands

| Task | Command |
|------|---------|
| Start app | `streamlit run app.py` |
| Run tests | `python3 -m pytest tests/ -v` |
| Offline evaluation | `python evaluation/run_eval.py` |
| Recreate DB | `rm data/dealbrief.db && streamlit run app.py` |

---

## Architecture

```
Streamlit UI (app.py)
      │
      ▼
Workflow Orchestration (services/workflow.py)
      │
      ├──▶ LLM Adapter (services/llm.py) ───▶ OpenRouter
      │
      └──▶ Memory Adapter (services/memory.py) ──▶ Hindsight Cloud
                                              (per-deal bank: deal-bank-{deal_id})
```

- **Memory isolation**: Each deal gets its own Hindsight bank
- **Retention only after approval**: No unverified facts stored
- **Bounded recall**: Default 1200 token budget for briefings

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| LLM not working | Verify `OPENROUTER_API_KEY` in `.env` |
| Hindsight unavailable | App runs in demo mode; add `HINDSIGHT_API_KEY` for real memory |
| DB errors | Delete `data/dealbrief.db` and restart |
| Import errors | Ensure venv active + `pip install -r requirements.txt` |

---

## Evaluation Harness

```bash
python evaluation/run_eval.py
```

Measures (offline, no API calls):
- Retrieval hit rate
- Commitment recall accuracy
- Briefing factual groundedness
- Cross-deal leakage
- Empty memory honesty rate

---

## License

MIT