
## Stage 16 — Human-governed incident response workflows

Stage 16 adds reusable, workspace-scoped response workflow definitions and incident-triggered response runs. Operators can select only the existing allowlisted response actions, trigger a workflow for an owned incident, review the severity-based escalation preview, approve the run, and execute a dry-run checklist. Every state transition is recorded in the incident timeline.

API endpoints:

- `POST /api/v1/response/workflows` and `GET /api/v1/response/workflows`
- `POST /api/v1/response/incidents/{incident_id}/trigger?workflow_id={workflow_id}`
- `GET /api/v1/response/runs`
- `POST /api/v1/response/runs/{run_id}/approve`
- `POST /api/v1/response/runs/{run_id}/dry-run`

**Safety boundary:** this stage does not send emails/pages, execute shell commands, restart services, call AWS/Kubernetes APIs, or change production state. Escalation entries are notification previews marked `queued_preview`, not delivered notifications. The workflow approval is an operator gate but does not yet enforce two-person approval. Live remediation remains disabled; a successful dry-run produces an operator checklist only.
