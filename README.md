# DealBrief AI — Six-person team kit

This pack organizes a five-hour MVP build for DealBrief AI: a sales meeting intelligence agent that extracts verified deal facts, stores approved meeting experiences in Hindsight, recalls relevant history, and prepares evidence-grounded meeting briefs.

## Product scope

**MVP:** create a deal → paste meeting notes → extract structured facts → human review/approve → retain approved meeting in Hindsight → ask for a next-meeting brief → show retrieved memory evidence.

**Out of scope for the five-hour MVP:** live call recording, PSTN telephony, CRM/calendar integrations, autonomous email sending, multi-agent frameworks, Kubernetes, and production multi-tenant billing.

## Team

| Person | Ownership | Branch |
|---|---|---|
| Karthikeya | Workflow orchestration and integration | `feat/workflow-karthikeya` |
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

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

The repository's real `requirements.txt`, `.env.example`, and app entry point should be created/verified by the team. Never commit `.env` or real customer data.
