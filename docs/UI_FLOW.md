# DealBrief AI — UI Flow & Architecture

## Layout & Navigation

DealBrief AI uses a **single-entry Streamlit app** (`app.py`) backed by modular UI views and components under `ui/`:

- `app.py` — Entry point, session state initialization, sidebar (deal selector, create deal, navigation, provider health), and view routing.
- `ui/views.py` — Screen renderers for:
  1. **Overview** (Home / Deal Overview)
  2. **Meetings** (Deal Workspace + Meeting Capture + Extraction Review)
  3. **Prepare Brief** (Next-Meeting Briefing + Historical Memory Evidence)
  4. **Follow-up Draft** (P1 Editable Email Draft)
- `ui/components.py` — Reusable cards, status badges, commitment tables, and structured extraction editors.
- `ui/helpers.py` — Pure Python validation, metrics, commitment aggregation, error sanitization, and follow-up draft generation.
- `ui/styles.py` — Restrained SaaS styling and status pills (`Confirmed`, `Inferred`, `Unconfirmed`, `Contradicted`, `Historical Fact`, `AI Recommendation`).

## 90-Second Demo Flow

1. **Overview**: View existing deals (stage, company, last meeting date, open commitments) or click **Create Deal** (or **Load Sample Demo Deals** when empty).
2. **Meetings (Deal Workspace)**: Select a deal in the sidebar or click **Open Workspace**. Review meeting history and open commitments, paste a meeting transcript (or click **Load Sample Transcript**), and click **Extract Facts**.
3. **Extraction Review**: Inspect extracted Summary, Stakeholders, Needs, Pain Points, Requirements, Objections, Competitors, Budget/Pricing, Decisions, Commitments, and Unknowns. Edit any field or status (`confirmed`, `inferred`, `unknown`, `contradicted`). Hindsight Retain is **not** called yet.
4. **Approve & Save**: Click **Approve & Save to Memory** to persist to SQLite and trigger Hindsight Retain. If DB save succeeds but Hindsight fails, the UI displays a `partial_success` recoverable warning.
5. **Prepare Brief**: Switch to **Prepare Brief** and click **Prepare me for the next meeting**. Inspect Deal Snapshot, Previous Discussion, Priorities, Objections, Competitor Context, Open Promises, Unresolved Questions, **AI Recommendations** (suggested agenda & questions), and **Historical Memory Evidence** with source identifiers.
6. **Follow-up Draft**: Switch to **Follow-up Draft** to review, edit, and copy an evidence-grounded follow-up email (never sent automatically).

## Service Contract Boundaries

The UI layer **never** imports `sqlite3`, `openai`, or `hindsight_client` directly. All data and AI operations go through:

- `services.workflow`: `analyze_meeting`, `approve_and_save_meeting`, `prepare_brief`, `create_deal`, `get_deal`, `list_deals`, `list_meetings`, `get_hindsight_health`, `get_llm_health`
- `services.deals`: `init_database`, `get_pending_commitments`
