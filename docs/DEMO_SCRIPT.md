# DealBrief AI — 90-Second Demo Script

**Goal:** Prove in under 90 seconds that DealBrief AI extracts verified deal facts, enforces human approval before saving to Hindsight memory, recalls deal-specific evidence for the next meeting, and isolates deals from each other.

---

## 0:00 – 0:15 | Introduce Acme Systems & First Meeting
1. Open the app (`streamlit run app.py`) on **Overview**.
2. Click **＋ Create Deal**, enter `Acme Systems Platform` / `Acme Systems` / `discovery`, and click **Save Deal**.
3. In **Meetings (Deal Workspace)**, note the clean empty state (*"No meetings recorded for this deal yet"*).
4. Click **Load Sample Notes** (or paste the Acme Systems transcript containing the `$60,000` budget ceiling, `CompetitorX`, `SOC 2 Type II` / `99.9% SLA` requirement, and Friday sales commitment) and click **Extract Facts**.

## 0:15 – 0:40 | Review Extracted Facts & Human Approval Gate
1. Show the **Review & Approve Extracted Facts** panel.
2. Point out that facts are clearly labeled **Confirmed**, **Inferred**, or **Unconfirmed** with supporting evidence quotes, and **Hindsight Retain has not been called yet**.
3. Edit a field or status if desired, then click **Approve & Save to Memory**.
4. Show the confirmation banner (`Meeting approved, saved to database, and retained in Hindsight memory`) and the new entry in **Meeting History** + **Open Commitments & Next Steps**.

## 0:40 – 1:10 | Next-Meeting Briefing & Recalled Evidence
1. Switch to **Prepare Brief** in the sidebar.
2. Click **Prepare me for the next meeting**.
3. Highlight:
   - **Historical Facts** (pricing objection `$75k vs $60k ceiling`, `CompetitorX`, `SOC 2 Type II`, open Friday commitment).
   - **AI Recommendations** (suggested agenda & questions) clearly separated from historical facts.
   - **Supporting Historical Memory Evidence** showing the exact `meeting_id` and source quotes.

## 1:10 – 1:30 | Cross-Deal Isolation & Follow-up Draft
1. Create or select a second deal (**Globex Corp**) in the sidebar.
2. Open **Prepare Brief** for Globex Corp and click **Prepare me for the next meeting** — show that it returns an honest empty-memory state with **zero Acme Systems leakage**.
3. Optionally switch back to Acme Systems -> **Follow-up Draft** to show the editable, copyable follow-up email (never sent automatically).

---

## Fallback Mode (If Live APIs Are Unavailable)
If OpenRouter or Hindsight Cloud is unreachable during the live demo:
- Use `data/fallback_demo.json` (clearly labeled **CACHED / MOCK DEMO DATA**) or run `python evaluation/run_eval.py` in a terminal to show the 22-case deterministic evaluation report with `0` cross-deal leakage.
- Never present cached/mock output as a live model response.
