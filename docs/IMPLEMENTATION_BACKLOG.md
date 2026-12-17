# DealBrief AI — first implementation backlog

## P0 — Must work for the demo

1. Create/select a deal.
2. Add meeting transcript/notes.
3. Extract structured meeting facts with MiMo.
4. Validate extraction with Pydantic.
5. Human reviews and approves extracted facts.
6. Store original notes, approved extraction and commitments in SQLite.
7. Retain approved meeting experience in Hindsight.
8. Recall relevant history for the same deal.
9. Generate next-meeting briefing from recalled facts.
10. Show source/evidence for briefing claims.
11. Load the sample dataset and run at least 10 evaluation questions.

## P1 — Add if P0 is stable

12. Follow-up email draft.
13. Pending commitment list and status updates.
14. Deal search and meeting history.
15. Better empty/error/loading states.
16. GitHub Actions tests and lint.
17. Deploy Streamlit demo.

## P2 — Post-hackathon / production

18. FastAPI service boundary if multi-client/API integrations require it.
19. PostgreSQL migration and migrations tooling.
20. Authentication, organization roles and tenant isolation.
21. Audit logs, backups, restore tests and data deletion workflow.
22. Rate limiting, usage budgets, telemetry and alerting.
23. Calendar/CRM/email integrations with explicit authorization.
24. Transcript upload and audio transcription.
25. Production deployment with HTTPS, secret management and CI/CD environments.

## Definition of done

An issue is done only when code is committed, tests pass, PR is reviewed, no secret is included, and a user-visible behavior can be demonstrated.
