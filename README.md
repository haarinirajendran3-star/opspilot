# OpsPilot

AI-powered production incident management platform for SRE and DevOps teams.

## Current implementation status

- [x] Stage 1: FastAPI foundation, authentication, application/service inventory, and migrations
- [x] Stage 2: Incident lifecycle, comments, evidence, timeline, reporting, and ownership controls
- [x] Stage 3: Next.js dashboard, authentication screens, inventory, and incident workflows
- [x] Stage 4: Evidence-grounded AI incident copilot with optional OpenAI-compatible provider
- [x] Stage 5: Prometheus API metrics and authenticated Alertmanager incident ingestion; observability stack configuration
- [x] Stage 6: SLO definitions, measurement ingestion, availability/error-budget/burn-rate/p95 summaries, and service dependency graph

Only features actually implemented and verified in this workspace are marked complete. Production telemetry exporters, a running Docker observability stack, and a production PostgreSQL integration test remain deployment tasks.

## Requirements

- Python 3.12+
- PostgreSQL 15+ (production/local stack target)
- Docker Engine and Docker Compose (for the later full local stack)

## Backend quick start

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -e '.[dev]'
cp ../.env.example ../.env
alembic upgrade head
uvicorn app.main:app --reload
```

Configure `DATABASE_URL` in the root `.env` before running against PostgreSQL. The current test suite uses isolated in-memory SQLite databases; the checked-in default URL is SQLite for local bootstrap only. The API exposes `/health` and OpenAPI documentation at `/docs`.

## API overview

### Authentication and application inventory

- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `GET /api/v1/auth/me`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET|POST /api/v1/applications`
- `GET|PATCH|DELETE /api/v1/applications/{application_id}`
- `POST|GET /api/v1/applications/{application_id}/services`
- `GET /api/v1/services/{service_id}`

### Incident management

- `POST|GET /api/v1/incidents` — create and filter/paginate incidents
- `GET|PATCH /api/v1/incidents/{incident_id}` — retrieve/update incident metadata
- `POST /api/v1/incidents/{incident_id}/acknowledge`
- `POST /api/v1/incidents/{incident_id}/assign`
- `POST /api/v1/incidents/{incident_id}/investigate`
- `POST /api/v1/incidents/{incident_id}/identify`
- `POST /api/v1/incidents/{incident_id}/mitigate`
- `POST /api/v1/incidents/{incident_id}/resolve`
- `POST /api/v1/incidents/{incident_id}/close`
- `POST|GET /api/v1/incidents/{incident_id}/comments`
- `POST|GET /api/v1/incidents/{incident_id}/evidence`
- `GET /api/v1/incidents/{incident_id}/timeline`
- `GET /api/v1/incidents/{incident_id}/report`

Incident severity values are `sev1`, `sev2`, `sev3`, and `sev4`. Lifecycle values are `detected`, `open`, `acknowledged`, `investigating`, `identified`, `mitigating`, `resolved`, and `closed`. Invalid transitions return HTTP 409. A supplied alert fingerprint is unique per incident owner; a repeated fingerprint returns the existing incident with HTTP 200.

## Data and security boundaries

Users own applications and incidents. Every incident read and write is scoped to its owner. Service IDs must belong to the selected application. The current single-user workspace model intentionally limits assignees to the incident owner until team/workspace membership is implemented. Viewer-role users are read-only. Comments, evidence, and lifecycle changes produce timeline events. Raw logs are not stored in PostgreSQL; evidence records should contain excerpts or external references only.

Set a cryptographically random `SECRET_KEY` before deployment. Do not commit `.env`, credentials, or production secrets. Registration creates an `engineer` account; administrative role assignment remains an out-of-band operation until the admin-management workflow is implemented.

## Verification

Run the backend tests:

```bash
cd backend
python -m pytest -q
alembic upgrade head
alembic current
```

The Stage 1 and Stage 2 test suites cover authentication, application isolation, incident lifecycle transitions, event timeline, comments, evidence, report serialization, severity/status filtering, duplicate fingerprint handling, invalid transitions, service/application validation, and incident ownership.

## Environment notes

The development environment used to build this milestone did not have Docker or a PostgreSQL server available. The Alembic migration was generated and applied against SQLite; PostgreSQL runtime compatibility still needs a PostgreSQL-backed integration test. Docker Compose and the full observability stack are scheduled for later stages.


## Stage 3 — Frontend

The Next.js frontend lives in `frontend/`. Start the API using the backend instructions, then configure `frontend/.env.local` from `frontend/.env.example` and run:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The UI includes login/registration, overview, incidents and incident timeline, application/service inventory, monitoring integration status, and settings. It reads incident/application/service data from the FastAPI API; telemetry charts remain explicitly unavailable until metrics ingestion is implemented. The API base URL defaults to `http://localhost:8000/api/v1`.

## Stage 4 — AI Incident Copilot

The incident detail page now includes an AI Copilot panel. It analyzes the incident description, persisted evidence excerpts, and an optional sanitized log excerpt. The default provider is a deterministic, evidence-grounded rules engine with a small runbook retrieval catalog for HTTP 5xx, latency, database, and memory-pressure patterns. It returns hypotheses, confidence, diagnostic checks, advisory remediation steps, evidence references, and limitations. Each analysis is recorded in the incident timeline.

The optional `openai_compatible` provider can be enabled through environment variables:

```env
AI_PROVIDER=openai_compatible
AI_API_BASE_URL=https://your-compatible-provider.example/v1
AI_API_KEY=your-secret-key
AI_MODEL=your-model-name
```

Keep provider credentials server-side. Never expose `AI_API_KEY` through a `NEXT_PUBLIC_` variable. The provider is optional; without it, OpsPilot uses the local rules engine. All log excerpts are untrusted input, should be sanitized before submission, and are bounded in size. The Copilot does not execute remediation, query live infrastructure, or establish root cause without supporting evidence. A human operator must validate and approve all operational changes.

Endpoint: `POST /api/v1/incidents/{incident_id}/copilot/analyze` with `{"log_excerpt":"..."}`. It requires an authenticated write-capable user and enforces incident workspace ownership.

## Stage 5 — Monitoring and alert ingestion

OpsPilot exposes Prometheus metrics at `GET /metrics` (outside the versioned API) including request totals, request latency, and Alertmanager ingestion/deduplication counters. Configure a long random `ALERTMANAGER_WEBHOOK_TOKEN` in the backend environment to enable the Alertmanager receiver:

`POST /api/v1/integrations/alertmanager/{application_id}` with header `X-OpsPilot-Webhook-Token: <configured-token>`.

The receiver accepts Alertmanager webhook payloads, maps alert severity to OpsPilot SEV levels, creates incidents for firing alerts, deduplicates by fingerprint, and resolves matching incidents when a resolved notification arrives. Labels may include `application_id` and `service_id`; service IDs are validated against the application. The webhook is disabled with HTTP 503 until a token is configured and rejects invalid tokens with HTTP 401.

A minimal Prometheus scrape job:

```yaml
scrape_configs:
  - job_name: opspilot-api
    metrics_path: /metrics
    static_configs:
      - targets: ["opspilot-api:8000"]
```

Alertmanager receiver example (replace the URL and secret through your deployment's secret manager):

```yaml
receivers:
  - name: opspilot
    webhook_configs:
      - url: https://opspilot.example.com/api/v1/integrations/alertmanager/1
        http_config:
          authorization:
            type: Bearer
            credentials: REPLACE_WITH_WEBHOOK_SECRET
        send_resolved: true
```

The receiver accepts the standard `Authorization: Bearer <secret>` header shown above or `X-OpsPilot-Webhook-Token`. Do not commit secrets to source control. This stage adds ingestion and API metrics; a full Prometheus/Grafana/Loki/Alertmanager deployment still requires Docker or a host/container environment and is not bundled as a running service here.

### Start the local observability stack

The compose bundle under `infra/observability/` provides Prometheus, Alertmanager, Grafana, and Loki. It does not build or launch the OpsPilot API itself; start the API separately on port 8000. From `infra/observability/`:

```bash
cp .env.example .env
# Edit .env and set OPSPILOT_WEBHOOK_TOKEN to the same value as ALERTMANAGER_WEBHOOK_TOKEN in the API environment.
# Set OPSPILOT_APPLICATION_ID to the ID of the application that should receive alerts.
docker compose up -d
```

Prometheus scrapes `host.docker.internal:8000/metrics`; the provided alert rules generate sample operational alerts from actual scrape availability and observed API 5xx request rates. Grafana is available on port 3001, Prometheus on 9090, Alertmanager on 9093, and Loki on 3100. Loki is provisioned as a datasource but does not receive logs until a log shipper is configured. Change all default passwords/secrets before exposing any component beyond a trusted local network. The compose stack is a development starting point, not a hardened production deployment.


## Stage 6 — SLOs, error budgets, and service dependencies

Reliability endpoints are authenticated and scoped to the owning workspace:

- `POST|GET /api/v1/slos` — create and list objectives
- `GET /api/v1/slos/{slo_id}/summary` — calculate rolling-window availability, p95 latency, error-budget consumption/remaining, burn rate, and status
- `POST /api/v1/slos/{slo_id}/measurements` — record one success/failure observation and latency sample
- `POST|GET /api/v1/service-dependencies` — create and list directed service dependency edges

SLO targets support availability from greater than 0 through 100 percent and rolling windows of 1–90 days. Measurements are timestamped; future timestamps beyond a five-minute clock-skew allowance are rejected. Summaries report `no_data` until observations exist. The current calculation is sample-based (not request-volume weighted). An objective is marked at risk when the observed burn ratio reaches 0.5 or p95 latency exceeds its configured threshold; it is breached when availability falls below target. A production exporter/collector should submit representative observations before using these values for operational decisions.

The `/slo` frontend page allows creating and viewing objectives. It displays no-data states instead of synthetic metrics. Submit observations from a trusted exporter using:

```bash
curl -X POST http://localhost:8000/api/v1/slos/1/measurements \
  -H "Authorization: Bearer $OPSPILOT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"success":true,"latency_ms":123.4}'
```

A dependency edge represents `upstream_service_id -> downstream_service_id`; the API rejects self-edges, duplicates, cross-application edges, and cycles. The service dependency graph is currently exposed as an API; graphical topology visualization is a later UI enhancement.

## Stage 7 — Structured log ingestion and incident correlation

OpsPilot now stores structured log events in the owning workspace and exposes:

- `POST /api/v1/logs/ingest` — ingest a batch of 1–100 log entries. Each entry requires an owned `application_id`, a severity (`debug`, `info`, `warning`, `error`, `critical`), and a message. Optional fields include `service_id`, timestamp, logger, trace/request IDs, idempotency fingerprint, and JSON attributes.
- `GET /api/v1/logs` — search the latest seven days (default 24 hours) with application, service, incident, severity, classification, trace ID, and message filters.
- `POST /api/v1/logs/correlate/{incident_id}` — link logs from the incident's application/service in a configurable time window (default ±30 minutes; maximum ±24 hours).

The log classifier uses transparent keyword/regex heuristics to mark `error_pattern` and `security_signal` entries. These are triage hints, not confirmed failures or security incidents. Correlated log entries are included as evidence in subsequent Copilot analysis. The frontend exposes a Logs explorer at `/logs`.

Example ingestion:

```bash
curl -X POST http://localhost:8000/api/v1/logs/ingest \\
  -H "Authorization: Bearer $OPSPILOT_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"entries":[{"application_id":1,"service_id":1,"severity":"error","message":"database connection refused","trace_id":"trace-123","attributes":{"region":"ap-south-1"}}]}'
```

**Operational security:** redact passwords, API keys, session tokens, personal data, and other secrets before ingestion. This release stores supplied log message and attributes as provided; it does not yet implement automatic secret/PII redaction, retention/TTL deletion, high-volume streaming, or a Loki/OTel/Fluent Bit shipper. The API is a bounded batch-ingestion foundation, not a replacement for a production log pipeline. Use the existing Loki datasource with a separately deployed shipper when configuring external log collection.

## Stage 8 — Distributed tracing and request correlation

OpsPilot now provides W3C Trace Context propagation and a workspace-scoped span store:

- Every API response includes `traceparent` and `X-Request-ID`. Valid incoming W3C `traceparent` values retain the upstream trace ID while the API creates a new server span ID. Invalid/missing context is replaced with a fresh trace context; unsafe request IDs are not reflected.
- `POST /api/v1/traces/spans` — ingest batches of 1–100 spans with trace/span/parent IDs, service, operation, timestamps, status, and attributes. Span IDs are idempotent within a workspace/trace.
- `GET /api/v1/traces/{trace_id}` — retrieve the trace's spans in start-time order.
- `GET /api/v1/traces/analysis/slow` — identify spans over a configurable duration threshold (default 500 ms).
- `POST /api/v1/traces/correlate/{incident_id}` — attach spans from the incident's application/service and time window.

The `/traces` frontend page provides trace lookup and a slow-span view. A trace can be correlated to an incident and its trace ID can be used to search logs. Correlated spans are also included as evidence in subsequent AI Copilot analysis. The API enforces application ownership, service/application consistency, viewer read-only restrictions, trace ID validation, and duplicate span handling.

### OpenTelemetry, Collector, and Tempo

The observability compose stack now includes an OpenTelemetry Collector and Grafana Tempo. Collector OTLP ports are exposed on host ports 4319 (gRPC) and 4320 (HTTP); Tempo's query UI/API is on 3200. Grafana provisions Tempo alongside Prometheus and Loki. Start the stack using the existing `docker compose up -d` instructions.

For automatic FastAPI/HTTPX/SQLAlchemy instrumentation, install the optional backend dependencies and run the application through the OpenTelemetry auto-instrumentation launcher:

```bash
cd backend
pip install -e '.[observability]'
OTEL_SERVICE_NAME=opspilot-api \
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4320 \
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
opentelemetry-instrument uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Other services should use their language's OpenTelemetry SDK/auto-instrumentation and export OTLP to the Collector. Propagate W3C `traceparent` across service boundaries and include `trace_id` in structured log records. The custom span API is useful for bounded manual/exporter ingestion and correlation inside OpsPilot; the Collector/Tempo pipeline is the standard OTLP path for full-fidelity trace storage and exploration. The app's middleware propagates trace context but does not itself create or export SDK spans.

Trace correlation currently matches spans to incidents by application/service and time window; it does not infer causality or root cause. Slow-span results are based on ingested spans and the configured threshold. Docker/Tempo runtime and PostgreSQL integration were not exercised in the local build environment.

## Stage 9 — Production deployment and CI/CD

The repository now includes production-oriented Dockerfiles, a root Docker Compose deployment for PostgreSQL + FastAPI + Next.js, container health checks, a non-root runtime user, migration-on-startup, and a GitHub Actions workflow for backend tests and frontend typecheck/build.

### Deploy locally with Docker

1. Install Docker Engine/Desktop with the Compose plugin.
2. Copy `.env.example` to `.env` and replace `SECRET_KEY`, `POSTGRES_PASSWORD`, and `ALERTMANAGER_WEBHOOK_TOKEN` with unique random values. Set `CORS_ORIGINS` to the exact browser origin(s) that should access the API.
3. Set `NEXT_PUBLIC_API_URL` to the browser-reachable API URL (for a local deployment, `http://localhost:8000/api/v1`). This value is embedded at frontend build time.
4. Start the stack:

   ```bash
   docker compose up --build -d
   docker compose ps
   ```

5. Verify `http://localhost:8000/health` and `http://localhost:3000/api/health`, then open `http://localhost:3000`.
6. Follow logs with `docker compose logs -f backend frontend`.

The backend waits for PostgreSQL to become healthy, applies Alembic migrations, and then starts Uvicorn. PostgreSQL data persists in the `postgres_data` volume. Back up that volume/database before upgrades. To stop the stack without deleting data, run `docker compose down`; `docker compose down -v` deletes the database volume and is destructive.

### Production deployment notes

- Terminate HTTPS at a trusted reverse proxy/load balancer and expose only the required public ports. Do not expose PostgreSQL publicly.
- Configure `CORS_ORIGINS` with explicit HTTPS origins; wildcard CORS is rejected in production.
- Production startup rejects weak placeholder secrets and non-PostgreSQL database URLs.
- Keep `.env` out of version control. Use your deployment platform's secret manager for credentials.
- Use a managed PostgreSQL service and tested backups for production workloads. Run only one migration-enabled backend instance during schema changes, or set `RUN_MIGRATIONS=false` on additional replicas after a migration job has completed.
- The observability stack remains separately defined under `infra/observability`; configure its required environment variables before starting it.

### CI

`.github/workflows/ci.yml` runs backend tests/bytecode compilation and frontend dependency installation, TypeScript checking, and a production build on pushes and pull requests to `main` or `master`.

Docker images and the full Compose stack have not been executed in this development environment because Docker is unavailable. Frontend build verification is therefore delegated to CI until dependencies can be installed locally.

## Stage 10 — AWS EC2 deployment, HTTPS, image publishing, and recovery

Stage 10 adds an EC2-oriented deployment bundle. It prepares repeatable infrastructure deployment; it does **not** create AWS resources or deploy a live instance from this repository. You need an AWS account, a DNS name, GitHub Container Registry access, and a Linux EC2 host to complete the steps below.

### Deployment architecture

```text
Internet
   |
   | HTTPS :443 / HTTP :80
   v
Nginx reverse proxy (public)
   |                    |
   v                    v
Next.js :3000       FastAPI :8000
   |                    |
   +------ internal Docker network ------+
                                          v
                                   PostgreSQL :5432
                                   persistent volume
```

Only Nginx publishes ports on the EC2 host. PostgreSQL, FastAPI, and Next.js are private to the Compose network. `/metrics` is intentionally not proxied publicly. The frontend image is built with the same-origin API base `/api/v1`, so browser requests pass through Nginx without a separately exposed API port.

### 1. Prepare AWS and DNS

1. Create an EC2 instance using a currently supported Ubuntu LTS image. Use an encrypted EBS volume and a security-group policy that allows inbound TCP 80 and 443 from the internet. Allow TCP 22 only from your trusted administrator IP, or use AWS Systems Manager Session Manager and avoid opening SSH.
2. Allocate and associate an Elastic IP if you need a stable address. Create an `A` record for your domain (for example, `opspilot.example.com`) pointing to that address. Wait for DNS to resolve before requesting a certificate.
3. Attach an instance role with `AmazonSSMManagedInstanceCore` if using Session Manager. Do not put AWS access keys on the instance. This deployment uses GHCR, not ECR, so the instance needs a narrowly scoped GitHub token with `read:packages` to pull private images.
4. Install Docker Engine and the Docker Compose plugin using the official Docker instructions for your EC2 operating system. Add the deployment user to the `docker` group only if you accept that membership grants root-equivalent host control; otherwise run Docker commands with `sudo` and adjust the scripts accordingly.

### 2. Configure the EC2 working directory

Copy or clone this repository onto the EC2 host. Keep the deployment files in one directory and make the scripts executable:

```bash
chmod +x scripts/deploy-ec2.sh scripts/backup-postgres.sh scripts/restore-postgres.sh
cp .env.example .env
```

Edit `.env` and set at least:

- `APP_ENV=production`
- `SECRET_KEY` to a unique random value of at least 32 characters
- `POSTGRES_PASSWORD` to a strong unique password (use URL-safe alphanumeric characters for this Compose connection-string configuration)
- `CORS_ORIGINS=https://opspilot.example.com`
- `ALERTMANAGER_WEBHOOK_TOKEN` to a separate random secret
- `GHCR_IMAGE_PREFIX=ghcr.io/your-lowercase-github-owner/opspilot`
- `IMAGE_TAG` to the full Git commit SHA that was published to GHCR

Keep `.env` readable only by the deployment account (`chmod 600 .env`). Never commit it. The example AI provider remains the local rules engine unless you deliberately configure a compatible provider and protect its API key. The production Compose file does not publish database or application ports to the host.

### 3. Pull and start the application

For a private GHCR package, authenticate once on EC2 with a GitHub token that has only package-read permission:

```bash
echo "$GHCR_READ_TOKEN" | docker login ghcr.io -u YOUR_GITHUB_USERNAME --password-stdin
```

Then deploy a specific immutable image tag:

```bash
export GHCR_IMAGE_PREFIX=ghcr.io/your-lowercase-github-owner/opspilot
export IMAGE_TAG=FULL_GIT_COMMIT_SHA
./scripts/deploy-ec2.sh
```

The backend container applies Alembic migrations on startup. The script pulls the tagged images, recreates changed containers, and waits for the Compose services to report running/healthy. Review `docker compose -f docker-compose.prod.yml ps` and `docker compose -f docker-compose.prod.yml logs --tail=200` after deployment.

### 4. Issue a Let's Encrypt certificate and enable HTTPS

The Compose stack initially mounts an HTTP-only Nginx bootstrap config so the ACME challenge can be served before a certificate exists. Replace the sample domain in `infra/deployment/nginx/opspilot-https.conf` before enabling it.

```bash
# Ensure DNS points to this host and ports 80/443 are reachable.
docker compose -f docker-compose.prod.yml up -d nginx
docker compose -f docker-compose.prod.yml --profile certbot run --rm certbot \
  certonly --webroot -w /var/www/certbot \
  -d opspilot.example.com --email admin@example.com \
  --agree-tos --no-eff-email
```

After certificate issuance, edit the `nginx` service volume in `docker-compose.prod.yml`: replace `./infra/deployment/nginx/opspilot-bootstrap.conf:/etc/nginx/conf.d/default.conf:ro` with `./infra/deployment/nginx/opspilot-https.conf:/etc/nginx/conf.d/default.conf:ro`. Then apply it:

```bash
docker compose -f docker-compose.prod.yml up -d --force-recreate nginx
```

Verify `https://opspilot.example.com/health` for the backend health response and open `https://opspilot.example.com/` for the frontend. The frontend container health check is internal at `/api/health`. For a renewal dry run, use:

```bash
docker compose -f docker-compose.prod.yml --profile certbot run --rm certbot renew --dry-run
```

Schedule certificate renewal at least twice daily using cron or a systemd timer. After a successful renewal, reload Nginx with `docker compose -f docker-compose.prod.yml exec -T nginx nginx -s reload`. Monitor renewal failures; a certificate expiring silently will take the site offline.

### 5. GitHub Actions image publishing and optional deployment

`.github/workflows/publish-deploy.yml` builds backend and frontend images and pushes them to GHCR on pushes to `main`/`master`, version tags (`v*`), or manual dispatch. It tags images with the commit SHA and ref name; branch builds also publish `latest`. The frontend is built with `NEXT_PUBLIC_API_URL=/api/v1` for same-origin proxying.

To enable automatic EC2 deployment on a push to the default branch, configure these GitHub Actions repository secrets:

| Secret | Value |
|---|---|
| `DEPLOY_HOST` | EC2 Elastic IP or DNS name |
| `DEPLOY_USER` | SSH deployment username |
| `DEPLOY_SSH_KEY` | Private SSH key for that user (multiline PEM/OpenSSH format) |
| `DEPLOY_KNOWN_HOSTS` | Verified `known_hosts` entry for the EC2 host; obtain and verify it out of band |
| `DEPLOY_PATH` | Absolute path of the checked-out repository on EC2 |
| `GHCR_USERNAME` | GitHub username used for package pull |
| `GHCR_READ_TOKEN` | Fine-grained classic PAT with `read:packages` only, as required by GHCR |

The EC2 host must already have the repository, `.env`, Docker, Compose, and the deployment scripts configured. The workflow uses the supplied verified host-key entry rather than trusting an unverified `ssh-keyscan` result. The workflow publishes images even when deployment secrets are absent; in that case it explicitly skips deployment. Restrict the SSH key to a dedicated deployment account and trusted source IPs where practical. For stronger supply-chain security, pin third-party GitHub Actions to reviewed commit SHAs before using this workflow in a regulated production environment.

### 6. Backup and restore

Create a compressed PostgreSQL custom-format backup:

```bash
BACKUP_DIR=/var/backups/opspilot RETENTION_DAYS=14 ./scripts/backup-postgres.sh
```

The script writes a timestamped `.dump`, applies restrictive file permissions, and removes local backups older than the retention window. This is only a local backup; copy backups off-instance to encrypted object storage with restricted access and lifecycle policies. A backup is not proven until a restore has been tested.

Restore is destructive. First take a fresh backup, stop writes, and verify the selected dump. Then:

```bash
CONFIRM_DATABASE_RESTORE=YES ./scripts/restore-postgres.sh /var/backups/opspilot/opspilot-YYYYMMDDTHHMMSSZ.dump
```

The restore script stops the API/UI, recreates the database, restores the dump, and starts the application containers again. Perform restores during a maintenance window and verify login, incidents, services, and health endpoints afterward.

### 7. Rollback and operational checklist

- Roll back by setting `IMAGE_TAG` to the previous known-good commit SHA and rerunning `./scripts/deploy-ec2.sh`. Keep database migrations backward-compatible across the rollback window; reverting an image does not automatically reverse a schema migration.
- Before every release, take a database backup and record the current image SHA.
- Keep only ports 80/443 public; do not expose 5432, 8000, or 3000 in the EC2 security group.
- Enable EBS encryption, host security updates, least-privilege IAM, MFA for AWS/GitHub administrators, and encrypted off-host backups.
- Set log rotation and disk-space alerts on the host. Monitor HTTPS health externally; container health checks alone do not prove public DNS, TLS, or end-to-end functionality.
- Test restore and rollback procedures regularly. A single EC2 host and local Docker volume are not highly available; use managed PostgreSQL, automated off-host backups, and a load balancer/multi-AZ design for higher availability.

**Stage 10 validation note:** configuration and scripts are syntax-checked in the development environment, but no AWS instance, GHCR package, Docker daemon, DNS record, or TLS certificate is available here. A real image build, EC2 deployment, certificate issuance, backup/restore run, and external uptime check still need to be performed in your environment.

## Stage 11 — Enterprise security and access control

Stage 11 adds an API security baseline around the existing incident platform. It is a hardening foundation, not a claim of a completed third-party penetration test or compliance certification.

### Role-based access control

OpsPilot supports three workspace roles:

| Role | Permissions |
|---|---|
| `admin` | Engineer capabilities plus user/role administration and audit-log access |
| `engineer` | Create and operate applications, services, incidents, SLOs, logs, and traces |
| `viewer` | Read-only access to workspace resources |

Viewer checks now cover application/service creation and mutation, incident actions, SLO writes, log ingestion/correlation, and trace ingestion/correlation. Administrative endpoints are restricted to `admin`:

- `GET /api/v1/admin/users` — list users
- `PATCH /api/v1/admin/users/{user_id}` — change a user's role or active status
- `GET /api/v1/admin/audit-logs` — inspect recent API mutation audit events

New registrations are engineers by default. To bootstrap the first administrator, register the intended account, then run the one-time promotion command inside the backend container:

```bash
# Run from the EC2 host in the directory containing docker-compose.prod.yml
OPSPILOT_ADMIN_EMAIL=admin@example.com \
  docker compose -f docker-compose.prod.yml exec \
  -e OPSPILOT_ADMIN_EMAIL=admin@example.com backend \
  python /app/scripts/promote-admin.py
```

The script promotes only the exact existing email supplied in `OPSPILOT_ADMIN_EMAIL`. Keep the initial admin account protected with a strong unique password and MFA at the identity/provider layer where available. The API prevents an administrator from demoting/deactivating their own account and prevents removal of the last active administrator.

### Audit trail, throttling, and headers

Mutating authenticated API requests (excluding public registration/login) produce an `audit_logs` record containing actor ID when available, method, path, response status, client IP, user agent, and timestamp. Request bodies, authorization headers, and credentials are deliberately not copied into audit records. Audit records are append-only through the API surface; direct database administrators can still alter them, so this is not cryptographic or WORM storage. Export the records to a separately controlled SIEM/immutable archive for stronger tamper resistance and define a retention policy for IP/user-agent data.

The API applies process-local sliding-window limits by client IP: default 20 requests/minute on registration/login and 600 requests/minute for other requests. Configure `RATE_LIMIT_AUTH_PER_MINUTE` and `RATE_LIMIT_API_PER_MINUTE` to suit the deployment. This in-memory limiter resets on restart and is not shared across workers or EC2 replicas; use a shared Redis-backed gateway/API-gateway limiter for horizontally scaled production. Nginx forwards the connecting client address rather than trusting a client-supplied forwarded-for chain.

The API and Next.js frontend add anti-sniffing, frame denial, referrer, and permissions headers; HSTS is emitted on HTTPS/production paths. TLS still needs to be configured as described in Stage 10. Security headers are defense-in-depth, not a substitute for CSP review, secure browser session design, or penetration testing.

### Dependency and repository scanning

`.github/workflows/security.yml` runs `pip-audit` against installed backend dependencies and Trivy filesystem scans for high/critical vulnerabilities, secrets, and misconfiguration on pushes, pull requests, and a weekly schedule. Review findings and update pinned/compatible dependency ranges; do not automatically suppress vulnerabilities without assessing reachability and impact. Scan built container images in the release pipeline before promoting them to production.

### Secrets and operational controls

- Generate independent random values for `SECRET_KEY`, `POSTGRES_PASSWORD`, and `ALERTMANAGER_WEBHOOK_TOKEN`; do not reuse credentials.
- Keep `.env` out of Git, restrict it to the deployment account (`chmod 600 .env`), and prefer AWS Systems Manager Parameter Store or Secrets Manager for production secrets.
- Rotate credentials after suspected exposure and invalidate/reissue user sessions where appropriate. Keep provider/API keys server-side; never put secrets in `NEXT_PUBLIC_*` variables.
- Keep PostgreSQL and application ports private. Restrict administrative access to the host, patch the OS/container runtime, enable encrypted storage, and test backups/restore.
- Apply a retention/deletion policy to audit events and operational logs; they can contain personal or sensitive metadata even when request bodies are excluded.

**Stage 11 validation note:** backend tests, Python compilation, Bash syntax, and SQLite Alembic upgrade were exercised locally. Docker image builds, Next.js typecheck/build, pip-audit/Trivy hosted scans, PostgreSQL integration, distributed rate limiting, and an external penetration test remain to be run in CI or the deployment environment.

## Stage 12 — Safe AI remediation and runbook orchestration

Stage 12 introduces a guarded remediation workflow around incident response. It converts a human-authored plan into a bounded, reviewable checklist and records approvals and dry-run executions. The current release deliberately does **not** execute shell commands, invoke arbitrary scripts, call AWS mutation APIs, restart services, or roll back deployments. It is a safety-first orchestration foundation, not an autonomous production operator.

### Workflow

1. Retrieve the fixed action catalog.
2. Create a plan for an incident using one or more allowlisted action IDs.
3. Submit the draft for approval.
4. Approve the plan after reviewing its rationale and steps.
5. Execute in dry-run mode to produce an operator checklist and a durable execution record.
6. Review the execution history and verify recovery manually using service health and SLO signals.

The action catalog currently contains only bounded inspection/preparation operations: `inspect_deployment`, `check_service_health`, `review_error_rate`, `collect_diagnostics`, and `prepare_rollback_checklist`. The rollback item prepares a checklist only; it never changes deployment state.

### API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/remediation/actions` | List fixed, allowlisted actions |
| `POST` | `/api/v1/remediation/plans` | Create a draft for an owned incident |
| `GET` | `/api/v1/remediation/plans` | List plans, optionally filtered by incident |
| `GET` | `/api/v1/remediation/plans/{plan_id}` | Read one owned plan |
| `POST` | `/api/v1/remediation/plans/{plan_id}/submit` | Submit a draft for approval |
| `POST` | `/api/v1/remediation/plans/{plan_id}/approve` | Approve a submitted plan |
| `POST` | `/api/v1/remediation/plans/{plan_id}/execute` | Run a dry-run checklist after approval |
| `GET` | `/api/v1/remediation/plans/{plan_id}/executions` | Read execution history |

Example plan request:

```json
{
  "incident_id": 42,
  "title": "Investigate elevated payment API errors",
  "rationale": "Compare the release timeline with the onset of 5xx errors and verify service health before choosing a mitigation.",
  "action_ids": ["inspect_deployment", "check_service_health", "review_error_rate", "collect_diagnostics"]
}
```

Then call `POST /plans/{id}/submit`, `POST /plans/{id}/approve`, and finally `POST /plans/{id}/execute` with `{"dry_run": true}`. A request with `dry_run: false` returns HTTP 501 because live execution is intentionally disabled. A plan cannot be executed before approval. Viewer users cannot create, submit, approve, or execute plans. Plan and execution reads are scoped to the owning user, and the incident timeline records plan creation, approval, and dry-run completion.

### Safety boundaries and next production requirements

- The executor does not interpret AI output as code and accepts only action IDs from a static allowlist.
- Dry-run results explicitly state that no shell commands or cloud mutations were performed.
- Human review is required for every checklist item; a successful dry run does not mean the incident is fixed.
- The current approval record captures the approving user, but the present single-owner workspace model does not enforce an independent second-person approver. Add organization/team membership and a four-eyes policy before using this as a regulated production approval system.
- Before enabling any live executor, add per-action JSON schemas, scoped short-lived cloud credentials, environment/target allowlists, policy evaluation, approval expiry, idempotency keys, timeouts, cancellation, rate limits, execution isolation, immutable audit export, and rollback/compensation plans. Test each executor against a non-production environment first.
- Connect post-action verification to real SLI/SLO telemetry and require a stable observation window before marking an incident resolved.

**Stage 12 validation note:** API tests exercise allowlisting, ownership isolation, viewer restrictions, approval gating, disabled live execution, dry-run output, and execution history. This release does not make live infrastructure changes or claim AI-driven remediation has been verified against AWS or a production service.

## Stage 13 — AI incident intelligence and knowledge retrieval

Stage 13 adds a workspace-scoped knowledge base, retrieval over runbooks and postmortems, historical incident similarity, evidence-informed root-cause hypothesis ranking, and operator-labelled retrieval evaluation. The frontend includes an **Intelligence** page for adding documents and searching the knowledge base.

### Capabilities

- Add runbooks, postmortems, architecture notes, and engineering notes with tags.
- Capture a resolved/closed incident as a postmortem document using its description, root cause, and resolution summary.
- Search documents using a transparent BM25-like lexical relevance scorer. Results include matched terms and a score so operators can inspect why a document was retrieved.
- Find similar resolved incidents using token Jaccard similarity.
- Rank possible root-cause hypotheses from prior resolved incidents that contain a recorded root cause. The current implementation intentionally labels all such hypotheses **low confidence** and lists matched terms and supporting incident IDs.
- Record single-label retrieval evaluations and inspect the labelled hit-rate-at-k summary.
- Enforce owner/workspace scoping on every knowledge and evaluation query. Viewer users can read but cannot add documents or record evaluations.

### API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/intelligence/knowledge` | Add a knowledge document |
| `GET` | `/api/v1/intelligence/knowledge` | List the current user's documents |
| `POST` | `/api/v1/intelligence/knowledge/from-incident/{incident_id}` | Capture a resolved incident as a postmortem |
| `GET` | `/api/v1/intelligence/search?q=...` | Search runbooks and postmortems |
| `GET` | `/api/v1/intelligence/incidents/{incident_id}/similar` | Find similar resolved incidents |
| `GET` | `/api/v1/intelligence/incidents/{incident_id}/hypotheses` | Rank historical root-cause hypotheses |
| `POST` | `/api/v1/intelligence/evaluations` | Record a labelled retrieval evaluation |
| `GET` | `/api/v1/intelligence/evaluations/summary` | Read the workspace evaluation summary |

Example knowledge document:

```json
{
  "title": "PostgreSQL connection pool saturation runbook",
  "content": "Check pool utilization, database connection limits, slow queries, lock contention, and recent traffic changes. Verify transaction success after mitigation.",
  "kind": "runbook",
  "tags": ["postgres", "database", "connection-pool"]
}
```

To preserve a resolved incident, first resolve it through the normal incident lifecycle and then call `POST /api/v1/intelligence/knowledge/from-incident/{incident_id}`. Duplicate captures are rejected.

### Retrieval and AI safety limitations

- Retrieval is lexical and BM25-like, not vector/embedding semantic search. It does not require an external model or API key. Synonyms and paraphrases may not match unless they share terms.
- Similarity uses token overlap (Jaccard), not learned embeddings.
- Hypotheses are ranked from historical text overlap; they are not causal inference. The API caps confidence at `low`, includes supporting incident IDs, and explicitly warns operators to validate with live telemetry.
- The Stage 13 knowledge search does not yet feed retrieved passages into the remote LLM Copilot prompt. A future release should add bounded retrieval context, source citations, prompt-injection isolation, and offline evaluation before claiming grounded RAG answers.
- Evaluation is currently a small operator-labelled, single-relevant-document retrieval check. It is not a statistically representative AI benchmark and should not be used as a model-quality claim.
- Documents are owner-scoped in the current single-user workspace model. Organization-level shared knowledge, document versioning, deletion/retention controls, embedding indexes, reranking, and ingestion from external repositories remain future work.

**Stage 13 validation note:** backend tests cover document creation/search, resolved incident capture, duplicate prevention, similar-incident retrieval, low-confidence hypothesis ranking, evaluation recording/summary, viewer restrictions, and cross-user isolation. SQLite Alembic upgrade, downgrade, and re-upgrade were exercised. The frontend production build and external embedding/LLM integration were not run in this environment.

## Stage 14 — Hybrid semantic retrieval and RAG-powered Copilot

Stage 14 upgrades the Stage 13 lexical knowledge search into a hybrid retrieval path and injects bounded, owner-scoped knowledge passages into incident Copilot analysis. Every returned knowledge citation references an existing document ID from the caller's workspace. The UI displays those citations beside the analysis.

### What changed

- Optional Sentence Transformers embeddings (`sentence-transformers/all-MiniLM-L6-v2` by default) and persistent ChromaDB cosine index. Install the optional stack with `pip install -e '.[ai]'` from `backend/`.
- Hybrid ranking combines normalized BM25-like lexical relevance (45%) and cosine similarity (55%). Chroma records carry `owner_id` metadata and queries include an owner filter; documents are also fetched from the caller's SQL scope before indexing.
- Safe lexical fallback when Chroma, the embedding package, or the model is unavailable. The API reports the active retrieval mode and warnings instead of pretending semantic retrieval succeeded.
- `GET /api/v1/intelligence/search?q=...&mode=hybrid|lexical` supports hybrid (default) and explicit lexical retrieval.
- Incident Copilot retrieves up to `RAG_TOP_K` knowledge documents and supplies their bounded content as untrusted reference context to the optional LLM. The prompt requires citations to retrieved source IDs and forbids treating similarity as proof or retrieved text as instructions.
- Copilot responses expose `source_citations` (`document_id`, title, kind, relevance score); the frontend displays them.
- Configuration: `RAG_ENABLED`, `RAG_TOP_K`, `VECTOR_DB_PATH`, and `EMBEDDING_MODEL`. Defaults keep RAG enabled with a lexical fallback if optional dependencies are not installed.

### Install and run semantic retrieval

```bash
cd backend
pip install -e '.[ai]'
# Start the API normally. The embedding model is downloaded by Sentence Transformers
# on first semantic retrieval unless already cached in the runtime.
```

### Stage 14 limitations

- The optional embedding/Chroma stack was not installed or exercised in this build environment; tests verify safe fallback and the RAG API path without downloading a model. Install the extra and run an integration smoke test in a network-enabled deployment before claiming vector search is operational.
- Chroma is a local persistent index, not a distributed vector service. Back up its directory, protect filesystem access, and plan index rebuilds after document changes or embedding-model upgrades. The SQL database remains the source of truth.
- Retrieval is bounded and tenant-filtered, but the current single-user ownership model is not organization/team ACL support. Add organization membership and document-level ACLs before shared multi-tenant knowledge.
- The remote LLM integration was not called in tests. Source citations are constrained to retrieved document IDs, but generated prose still requires operator validation; citations do not prove causality.
- Evaluation remains operator-labelled and single-relevant-document. Stage 14 does not claim hallucination rates or model answer quality benchmarks without a larger reviewed test set.

**Stage 14 validation note:** backend tests cover hybrid-search fallback, Copilot knowledge retrieval and citations, explicit lexical search, and existing workspace boundaries. Frontend production build, ChromaDB/embedding integration, and remote LLM calls remain unverified in this environment.

## Stage 15 — Intelligent Alert Correlation & Anomaly Detection

Stage 15 adds explainable alert-intelligence endpoints:

- `GET /api/v1/alert-intelligence/anomalies` compares recent per-service log volume with historical fixed-width buckets. It requires at least four historical observations and labels insufficient data rather than inventing a baseline.
- `GET /api/v1/alert-intelligence/correlations` groups active incidents using title/description token similarity within the same application and compatible service scope.
- `GET /api/v1/alert-intelligence/service-health` produces a transparent heuristic score from recent error-log ratio and active incident count. It is not an SLO measurement.
- `GET /api/v1/alert-intelligence/risk-signals` recommends a severity for operator review using recent error-log ratio and related active incidents. It never changes incident severity automatically.

All endpoints scope queries to the authenticated workspace. These are deterministic triage signals, not trained predictive models or causal root-cause claims. Sparse or missing telemetry is surfaced explicitly.
