# Prompt 4 — Nishitha(J): Streamlit UI engineer

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own the Streamlit pages and UI components. Keep the workflow/business logic in the service layer.

## Owned files
- `pages/` (or the agreed UI directory)
- `ui/`
- `assets/` (if needed)
- UI-specific tests/fixtures only with agreement

## Screens
1. Dashboard: list deals, recent meetings and pending commitments.
2. Deal detail: show company, deal stage and meeting timeline.
3. Meeting capture: paste meeting notes and submit for extraction.
4. Review: present extracted fields clearly; let the user edit and approve before memory retention.
5. Next-meeting briefing: show key points, objections, competitors, promises, next actions and memory evidence.
6. Follow-up: display generated email draft with copy action; no automatic sending.

## UX requirements
- Clean, polished, responsive layout suitable for a judge demo.
- Show loading indicators while the model or memory service runs.
- Show clear empty states when a deal has no meetings or memory.
- Show safe, actionable errors for provider failures.
- Distinguish confirmed facts from inferred/unknown facts.
- Never display API keys or internal secret configuration.
- Use synthetic demo data only.

## Integration rules
- Call functions through Karthikeya's agreed workflow/service interface.
- Do not edit `app.py` or another member's service module without agreement.
- Do not call OpenRouter or Hindsight directly from browser-side JavaScript.

## Acceptance test
A judge can create/select a deal, paste notes, review and approve extracted facts, then open a later briefing and see recalled evidence without needing manual terminal/API operations.

## Delivery
Commit on `feat/ui-nishitha`, run the UI smoke test, push and open a PR. Include screenshots in the PR if possible.
