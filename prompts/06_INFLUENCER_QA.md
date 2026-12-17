# Prompt 6 — Influencer: QA, evaluation, CI and demo

Read `prompts/COMMON_CONTEXT.md`, `docs/TEAM_PLAN.md` and `docs/INTEGRATION_CONTRACTS.md` first.

You own the integrated quality gate, synthetic evaluation fixtures, CI and demonstration documentation.

## Owned files
- `evaluation/`
- `tests/test_workflow.py`
- `tests/fixtures/`
- `.github/workflows/ci.yml`
- `docs/DEMO_SCRIPT.md`
- `docs/QUALITY_REPORT.md`

## Tasks
1. Create at least 5 fictional companies with 2–3 connected meetings each. Keep facts consistent across meetings.
2. Create at least 10 expected-answer questions: budget, requirements, objections, competitor, stakeholder, promise, due date and unresolved issue.
3. Add at least 3 edge cases: ambiguous budget, contradictory statements, and no prior memory. Add an injection-style transcript line and verify it is treated as data, not an instruction.
4. Write integrated tests for first meeting → approved facts → Retain → later Recall → evidence-grounded briefing. Mock external services in CI; provide separate manual cloud smoke-test steps.
5. Compare memory-enabled output to empty-memory baseline. Report measured results, not invented percentage improvements.
6. Add GitHub Actions to install dependencies and run pytest on pull requests and pushes.
7. Keep CI secrets-free by mocking OpenRouter/Hindsight; do not put real API keys in workflow YAML.
8. Prepare a truthful 60–90 second demo script and a list of known limitations.
9. Verify clean installation instructions from README and report missing setup steps.

## Non-goals
- Do not rewrite other members' modules to make tests pass; create a failing test and report the interface mismatch.
- Do not create production claims from synthetic data.

## Acceptance tests
- CI passes on the integrated branch.
- At least 10 memory questions have expected answers.
- Evidence and no-memory behavior are evaluated.
- Demo clearly shows first meeting saved and second meeting prepared using recall.

## Delivery
Commit on `feat/qa-influencer`, run tests, push and open a PR.
