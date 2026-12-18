# OpsPilot architecture notes

## Application shape

OpsPilot is being implemented as a modular monolith. HTTP routing is separated from persistence models, Pydantic schemas, configuration, and security helpers. SQLAlchemy 2.x is the persistence layer and Alembic owns schema evolution. PostgreSQL is the target deployment database; SQLite is used for isolated automated tests and bootstrap verification.

## Stage 1: identity and inventory

A user owns applications; applications own services. Database foreign keys cascade on deletion. API queries scope application and service access through the authenticated owner, returning 404 for resources outside that scope to avoid disclosing their existence. Passwords are Argon2 hashed. Access tokens are JWTs with persisted token identifiers; logout revokes the presented token.

## Stage 2: incident domain

An incident belongs to one application and optionally one service. It records severity (`sev1`–`sev4`), source, optional alert fingerprint, assignee, root-cause notes, resolution summary, and lifecycle timestamps. A unique `(owner_id, fingerprint)` constraint plus an API pre-check provides idempotent alert-to-incident creation per owner.

Incident lifecycle changes are explicit and validated in the API. The supported progression is detected → open → acknowledged → investigating → identified → mitigating → resolved → closed, with selected recovery transitions while work is in progress. Closed incidents are terminal. Invalid transitions return HTTP 409. Every creation, metadata update, assignment, comment/evidence addition, and status transition appends an incident event in the same database transaction.

Comments and evidence are separate relational entities. Evidence stores a bounded text excerpt and optional external reference; it is not intended to become a raw-log store. Reports assemble incident data, timeline, comments, and evidence from persisted records.

## Ownership and assignment boundary

This milestone is a single-user workspace foundation: each user's applications and incidents are private. Service references are validated against the incident's application. Assignee IDs are restricted to the incident owner until a first-class workspace/team membership model exists; this prevents cross-user assignment and accidental disclosure in the current data model. Viewer users can read but cannot mutate incidents.

## Known integration gaps

Prometheus, Loki, Alertmanager, AI investigation, RAG, MCP, and automated remediation are not wired yet. The incident source and fingerprint fields are foundations for webhook ingestion in a later milestone. PostgreSQL is the intended production database, but this workspace's available runtime has no PostgreSQL server or Docker daemon; database migrations have been exercised against SQLite only.

## AI Incident Copilot (Stage 4)

The Copilot is an advisory service behind the authenticated, write-authorized incident API. It combines incident metadata, stored evidence excerpts, operator-supplied sanitized logs, and a small keyword-retrieved runbook catalog. The default deterministic engine works without external credentials. An optional server-configured OpenAI-compatible chat-completions provider can be enabled; credentials remain backend-only and failures fall back to deterministic analysis. Analysis metadata is appended to the incident event timeline. No remediation tool or infrastructure execution interface is exposed. Hypotheses remain explicitly uncertain and operators must approve all changes.
