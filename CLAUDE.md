# CLAUDE.md

Project-specific context for AI coding assistants. Read this first.

## Project context

This is `run`, a code-execution sandbox built for the **Cloud Computing 2025–2026**
university course. The full spec lives in [`SPEC.md`](./SPEC.md) — read that
before making non-trivial changes.

**The goal is to pass the course cleanly with a strong demo and report, not
to build a product.** Bias toward the simplest thing that satisfies the spec
and the three course objectives (data-model + storage, deployment pipeline,
final report covering cloud-native maturity and SLA).

## What "good" looks like

- The deliverable is a working demo + a written report. Code that runs reliably
  during the *susținere* matters more than code that is elegant in the abstract.
- Every architectural choice should ladder up to one of the three cloud-native
  maturity axes (containerization & orchestration, automation, observability &
  resilience) or to a stated SLA concern in the report. If a change doesn't,
  it probably doesn't belong.
- Resist scope creep. See the **Avoid** section below.

## Stack at a glance

| Layer       | Tech                                                            |
|-------------|-----------------------------------------------------------------|
| API         | Python 3.12, FastAPI, Pydantic v2                               |
| Worker      | Python 3.12, `arq` (Redis-based async queue), `aiodocker`       |
| DB          | Postgres 16 via SQLAlchemy 2.0 async + Alembic                  |
| Queue / bus | Redis 7 (`arq` for jobs, pub/sub for live updates)              |
| Frontend    | React 18, Vite, TypeScript, Tailwind                            |
| Runtimes    | Alpine-based per-language images under `runtimes/`              |
| Deploy      | docker-compose on a self-hosted Linux server                    |
| CI/CD       | GitHub Actions → GHCR → SSH deploy on tag                       |
| Observ.     | Prometheus + Loki + promtail + Grafana                          |

## Repo layout

See [`SPEC.md §8`](./SPEC.md#8-repo-layout). Don't move files between
top-level directories without updating both the spec and the compose file.

## Commands

```bash
# install Python deps (uses uv)
uv pip install -e ./api -e ./worker

# run the stack locally
docker compose up -d postgres redis
docker compose up --build api worker web

# tests
pytest api worker -q
cd web && npm test

# lint
ruff check api worker
cd web && npm run lint

# format
ruff format api worker
cd web && npm run format

# type-check (relaxed config, not --strict)
mypy api worker

# build all runtime images
docker compose --profile runtimes build

# DB migrations
cd api && alembic revision --autogenerate -m "..."
cd api && alembic upgrade head
```

## Conventions

### Python

- Type-hint everything. `mypy` is configured *relaxed* — don't enable `--strict`.
- Async-first. Routes, DB calls, and worker tasks are `async def`. Don't introduce
  sync code unless there's a concrete reason (and add a comment if you do).
- Use Pydantic v2 `BaseModel` for request/response shapes. Never return raw dicts.
- Logging via `structlog` with JSON output. No `print()`.
- Don't catch broad `Exception` unless you're re-raising or it's at the top of the
  worker loop. Let FastAPI's exception handlers surface API errors.

### FastAPI

- Routes live in `api/src/run_api/routes/<resource>.py`, each file exporting a
  `router = APIRouter()`. Wire them in `main.py`.
- DB sessions are dependency-injected with `Depends(get_session)`. Don't open
  sessions inside route bodies.
- RESTful resource naming. No verbs in URLs.

### Worker

- Tasks live in `worker/src/run_worker/tasks/`. One task per file, default entry
  point is `run_job`.
- Pool state lives in-process **and** mirrored to a Redis set under
  `run:pool:<lang>`. Never trust the in-process view alone — a second worker
  replica must be able to see what's in use.
- **Kill + replace containers after every job.** Never reuse. The pool keeps
  things fast; reuse would leak state.

### Frontend

- Functional components only. Hooks for state.
- Tailwind utility classes inline. Only extract to a CSS file or a styled
  component when there's actual reuse.
- All API calls go through `web/src/api.ts`. Don't `fetch()` inside components.

### SQL / Migrations

- All schema changes via Alembic. Never edit Postgres by hand on the server.
- Schema in [`SPEC.md §3`](./SPEC.md#3-data-model) is the source of truth — if
  a migration diverges from it, update the spec in the same PR.

### Docker

- Runtime images stay tiny — Alpine or distroless. Goal is fast pulls and small
  attack surface.
- Service images (api, worker, web) use multi-stage builds: builder stage + slim
  runtime stage.
- Set a non-root `USER` in every Dockerfile.
- No secrets in images. Pass via env at runtime.

## Gotchas

- **The worker mounts the host Docker socket** (`/var/run/docker.sock`). This is
  documented in `SPEC.md §6` as a deliberate tradeoff. Don't try to "fix" this
  by switching to rootless Docker or Podman — it'll break the warm-pool flow
  and isn't needed for the project's threat model.
- **Job timeouts are enforced by the worker, not by Docker.** The worker
  schedules a `docker kill` after `timeout_ms + 500ms` grace. Don't reach for
  Docker's `--stop-timeout` etc. — they're unreliable for this.
- **Postgres `jobs.status` is the source of truth.** Redis pub/sub is
  fire-and-forget; clients that miss an event fall back to polling
  `GET /jobs/{id}`. Don't try to make Redis durable for state.
- **Live updates are SSE, not WebSockets.** One-way is enough, SSE is simpler.
- **Don't run `docker compose down -v`** during dev — it wipes the Postgres
  volume. Use `restart` or `down` without `-v`.

## Avoid (uni project, don't over-engineer)

If you find yourself reaching for any of the following, stop and check with the
human first. The report mentions several of these as "upgrade paths" — that
mention is sufficient for the maturity-axes discussion, no implementation needed.

- Don't add gVisor, Firecracker, or Kata Containers. Default Docker + the
  hardening flags in `SPEC.md §6` is the chosen baseline.
- Don't add multi-tenant auth, OAuth, SSO, or external IdP. One shared API
  token via env var is enough.
- Don't migrate from docker-compose to Kubernetes/Helm unless the human
  explicitly says "let's do the k3s milestone".
- Don't add OpenTelemetry collectors, Tempo, Mimir, or any observability stack
  beyond the existing Prom + Loki + Grafana.
- Don't add Postgres read replicas, sharding, partitioning, or PgBouncer.
- Don't add a CDN, signed URLs, or object storage for job outputs (they fit
  in Postgres).
- Don't refactor for "future flexibility" without a current requirement.
- Don't add new languages to the runtime set without updating SPEC.md and CI.

## Verifying changes

Before declaring work done:

1. Lint clean: `ruff check api worker` and `cd web && npm run lint`.
2. Tests green: `pytest api worker -q` and `cd web && npm test`.
3. Services start clean: `docker compose up --build api worker web`.
4. End-to-end check: `POST /jobs` with a Python `print("hi")` payload, confirm
   `GET /jobs/{id}` eventually returns `status: "done"` with the right stdout.
5. For frontend changes: load `http://localhost:5173`, submit a job, see it
   transition `queued → running → done` live.

## CI/CD reminder

- PRs run lint + tests (`ci.yml`).
- Push to `main` builds and pushes images to GHCR.
- Tag push (`v*`) triggers `deploy.yml`, which SSHes to the server and runs
  `docker compose pull && up -d`.
- Required GitHub secrets: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`.

## When in doubt

- Re-read `SPEC.md`.
- Default to the simpler option.
- If a change strengthens the report's maturity-axes or SLA sections, prefer it.
  If it doesn't, skip it.
- If you (the assistant) think we should deviate from anything in this file or
  in `SPEC.md`, raise it explicitly and explain *why it materially helps the
  demo, the report, or one of the three brief objectives* — don't just do it.
