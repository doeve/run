# `run` — Code Execution Sandbox

> A small, cloud-native online judge. Submit code in one of several languages
> over a REST API, get the output back. Built around a pre-warmed Docker pool
> for low latency, with a React UI on top.
>
> **Course:** Cloud Computing 2025–2026 · Theme T1 (General, Red Pill)
> **Target host:** self-managed Linux server (dual Xeon E5 / 64GB / 7TB)
> **Status:** spec / v0

---

## 1. Goals & non-goals

**In scope**
- Multi-language code execution exposed as a REST API.
- Pre-warmed Docker container pool per language for fast cold-starts.
- Web UI for submitting code and inspecting run history.
- Microservices decomposition with at least two REST APIs (submission + retrieval, plus support endpoints).
- CI/CD via GitHub Actions, deployed to the self-hosted server.
- Observability stack (Prometheus + Grafana + Loki) sufficient to discuss the cloud-native maturity axes in the report.

**Out of scope (uni project, be honest about it)**
- Production-grade isolation against motivated adversaries — we use Docker hardening flags, not gVisor or Firecracker. Mentioned in the SLA section as known limitation + upgrade path.
- Multi-tenant auth (single API token is enough for the demo).
- GPU workloads.
- Persistent user accounts beyond a token table.

---

## 2. Architecture

```mermaid
flowchart LR
  user[User] --> web[web · React/Vite]
  web --> api[api · FastAPI]
  api <--> db[(postgres · jobs)]
  api -->|enqueue| redis[(redis · queue + pubsub)]
  redis -->|pop job| worker[worker · Python]
  worker -->|exec in warm container| docker[Docker daemon]
  docker --> runtimes[runtime containers<br/>python · node · go · c]
  worker -->|update| db
  worker -->|notify| redis
  api -.->|SSE/poll| web
  prom[prometheus] -.scrape.-> api & worker
  graf[grafana] --> prom
  loki[loki] <-.logs.- api & worker
```

**Services**

| Service     | Tech                  | Role                                                              |
|-------------|-----------------------|-------------------------------------------------------------------|
| `web`       | React + Vite + Tailwind | Submission form, job list, live result view                     |
| `api`       | FastAPI (Python 3.12) | REST API, persists jobs, enqueues, streams updates                |
| `worker`    | Python 3.12           | Maintains warm pool, executes jobs via `docker exec`, updates DB  |
| `redis`     | Redis 7               | Job queue (Redis Streams via `arq`) + pubsub for live updates     |
| `postgres`  | Postgres 16           | Jobs table, optional users/tokens                                 |
| `prometheus`| Prometheus            | Metrics scraping                                                  |
| `grafana`   | Grafana               | Dashboards                                                        |
| `loki` + `promtail` | Loki          | Log aggregation                                                   |

Two REST surfaces, satisfying the brief:
1. **Submission API** (`/jobs`) — create, list, retrieve, stream.
2. **Catalog API** (`/languages`, `/runtimes`, `/healthz`) — language metadata and health.

---

## 3. Data model

```sql
create type job_status as enum
  ('queued','running','done','failed','timeout','crashed');

create table jobs (
  id           uuid primary key default gen_random_uuid(),
  language     text not null,
  source       text not null,
  stdin        text,
  timeout_ms   int not null default 5000,
  memory_mb    int not null default 256,
  status       job_status not null default 'queued',
  exit_code    int,
  stdout       text,
  stderr       text,
  runtime_ms   int,
  memory_peak_kb int,
  created_at   timestamptz not null default now(),
  started_at   timestamptz,
  finished_at  timestamptz
);

create index jobs_created_idx on jobs (created_at desc);
create index jobs_status_idx  on jobs (status);
```

Optional `api_tokens` table if you want a token gate; for the demo a single env-var token is fine.

---

## 4. REST API

Base path: `/api/v1`. Auth: `Authorization: Bearer <token>` (single shared token for the demo).

### `POST /jobs` — submit
```json
// request
{
  "language": "python",
  "source": "print(sum(range(10)))",
  "stdin": null,
  "timeout_ms": 5000,
  "memory_mb": 256
}

// 202 Accepted
{ "id": "9f3a…", "status": "queued" }
```

### `GET /jobs/{id}` — fetch
```json
{
  "id": "9f3a…",
  "language": "python",
  "status": "done",
  "exit_code": 0,
  "stdout": "45\n",
  "stderr": "",
  "runtime_ms": 38,
  "memory_peak_kb": 8240,
  "created_at": "...",
  "started_at": "...",
  "finished_at": "..."
}
```

### `GET /jobs/{id}/stream` — Server-Sent Events
Pushes `status` transitions and the final result. The frontend uses this; clients without SSE poll `GET /jobs/{id}` every 500ms.

### `GET /jobs?limit=20&cursor=…` — list
Cursor-paginated, newest first.

### `GET /languages`
```json
[
  {"id":"python","version":"3.12","image":"run/runtime-python:3.12","ext":".py"},
  {"id":"node","version":"20",  "image":"run/runtime-node:20",    "ext":".js"},
  {"id":"go",    "version":"1.22","image":"run/runtime-go:1.22",  "ext":".go"},
  {"id":"c",     "version":"gcc14","image":"run/runtime-c:14",    "ext":".c"}
]
```

### `GET /healthz`, `GET /readyz`
Standard liveness/readiness probes.

---

## 5. Worker behavior

The worker is the interesting part — the rest is plumbing.

**Pool maintenance.** On startup the worker reads `POOL_SIZE_PER_LANG` (default 3) and starts that many idle containers per language. Each idle container runs nothing — it's just a long-lived `sleep infinity` with the language toolchain available. Their IDs are tracked in an in-process pool plus a Redis set so other worker replicas don't grab the same container.

**Job execution (pseudocode).**
```python
async def run_job(job: Job):
    container = await pool.acquire(job.language)        # ≈ 0ms (in-memory take)
    try:
        await write_source(container, job)              # docker cp or stdin via exec
        result = await docker_exec(
            container, job.cmd,
            timeout_ms=job.timeout_ms,
        )
        await save_result(job, result)
    finally:
        # one-shot containers: kill + replace, never reuse
        asyncio.create_task(pool.replace(container))
        await publish(f"jobs:{job.id}", {"status": result.status})
```

**Why "kill + replace" instead of reusing.** Simpler reasoning: every job gets a fresh filesystem state and fresh process tree, no leakage between submissions. The pool size is the knob; replacement happens in the background so the hot path stays fast.

**Latency budget.** Pre-warmed `docker exec` lands around 20–40ms in practice on this hardware. Add ~5ms queue + Postgres write and you're well under 100ms end-to-end for a fast program. The user's program is then the dominant cost.

---

## 6. Sandboxing

Reasonable hardening for a uni project — not Fort Knox, but defensible. Every job container runs with:

```bash
docker run -d --rm \
  --name "$container_id" \
  --network=none \
  --read-only \
  --tmpfs /tmp:size=64m,mode=1777 \
  --tmpfs /work:size=64m,mode=1777 \
  --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --pids-limit=128 \
  --memory=256m --memory-swap=256m \
  --cpus=1 \
  --ulimit nofile=128:128 \
  --user=65534:65534 \
  "run/runtime-$lang"
```

Timeouts are enforced by the worker (Docker's own timeout handling is unreliable): `docker kill` after `timeout_ms + 500ms` grace. The container being one-shot means killing it is fine — pool replacement just spins up a fresh one.

**Known limitations to mention in the report:**
- Default Docker means a kernel exploit in user code can escape the container. For the threat model of "code submitted by me, classmates, the prof", this is fine.
- Upgrade path: install gVisor and add `--runtime=runsc` — single flag, no other code changes. Worth a paragraph in the SLA section as the "production hardening" tier.

---

## 7. Runtime images

One Dockerfile per supported language under `runtimes/<lang>/`. Keep them minimal — Alpine where possible, distroless where the toolchain allows.

```dockerfile
# runtimes/python/Dockerfile
FROM python:3.12-alpine
RUN adduser -D -u 65534 sandbox || true
WORKDIR /work
USER 65534
CMD ["sleep", "infinity"]
```

The compile-then-run languages (Go, C) build inside the container as part of the exec, with the compile time counted into `runtime_ms`. Optionally split into `compile` + `run` phases later if you want separate timing.

---

## 8. Repo layout

```
run/
├── README.md
├── SPEC.md                       # this file
├── docker-compose.yml            # full stack for local dev + prod
├── docker-compose.override.yml   # dev-only overrides (hot reload, etc.)
├── .env.example
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── deploy.yml
├── api/
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── src/run_api/
│       ├── main.py
│       ├── routes/
│       ├── db.py
│       └── queue.py
├── worker/
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── src/run_worker/
│       ├── main.py
│       ├── pool.py
│       └── exec.py
├── web/
│   ├── Dockerfile
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│       ├── App.tsx
│       ├── components/
│       └── api.ts
├── runtimes/
│   ├── python/Dockerfile
│   ├── node/Dockerfile
│   ├── go/Dockerfile
│   └── c/Dockerfile
├── deploy/
│   ├── compose/                  # prod compose + .env template
│   └── observability/            # prometheus.yml, grafana dashboards, loki config
└── docs/
    ├── architecture.md
    └── runbook.md
```

---

## 9. Local development

```bash
cp .env.example .env
docker compose up -d postgres redis
docker compose up --build api worker web
# api at  http://localhost:8000/docs
# web at  http://localhost:5173
```

Runtime images are built once and cached:
```bash
docker compose --profile runtimes build
```

---

## 10. CI/CD — GitHub Actions

Two workflows, kept simple.

### `.github/workflows/ci.yml` — runs on every PR
```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]

jobs:
  lint-test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env: { POSTGRES_PASSWORD: postgres }
        ports: [5432:5432]
        options: >-
          --health-cmd pg_isready --health-interval 5s --health-retries 5
      redis:
        image: redis:7
        ports: [6379:6379]
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - name: Install backend deps
        run: |
          pip install uv
          uv pip install --system -e ./api -e ./worker
          uv pip install --system pytest ruff mypy
      - name: Lint Python
        run: ruff check api worker
      - name: Test Python
        run: pytest api worker -q

      - uses: actions/setup-node@v4
        with: { node-version: "20" }
      - name: Install web deps
        working-directory: web
        run: npm ci
      - name: Lint web
        working-directory: web
        run: npm run lint
      - name: Test web
        working-directory: web
        run: npm test -- --run

      - name: Lint Dockerfiles
        uses: hadolint/hadolint-action@v3.1.0
        with: { recursive: true }

  build-images:
    needs: lint-test
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions: { contents: read, packages: write }
    strategy:
      matrix:
        image: [api, worker, web,
                runtimes/python, runtimes/node, runtimes/go, runtimes/c]
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/build-push-action@v6
        with:
          context: ./${{ matrix.image }}
          push: true
          tags: |
            ghcr.io/${{ github.repository }}/${{ matrix.image }}:latest
            ghcr.io/${{ github.repository }}/${{ matrix.image }}:${{ github.sha }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

### `.github/workflows/deploy.yml` — runs on tag push
```yaml
name: deploy
on:
  push:
    tags: ["v*"]
  workflow_dispatch:

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Deploy via SSH
        uses: appleboy/ssh-action@v1.0.3
        with:
          host:     ${{ secrets.DEPLOY_HOST }}
          username: ${{ secrets.DEPLOY_USER }}
          key:      ${{ secrets.DEPLOY_SSH_KEY }}
          script: |
            cd /opt/run
            git fetch --tags && git checkout ${{ github.ref_name }}
            docker compose pull
            docker compose up -d --remove-orphans
            docker image prune -f
```

**Secrets to add in GitHub repo settings:** `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`. The SSH key is a deploy-only user on your server with permission to `docker compose` and pull from GHCR.

**Stretch (mention in the report):** swap the SSH step for a GitOps approach — install ArgoCD or FluxCD on a k3s cluster on the server, have it watch the repo, and a tag push automatically rolls. Same effect, more cloud-native story for the maturity assessment.

---

## 11. Observability

Three components, all in `docker-compose.yml`:

- **Prometheus** scraping `/metrics` on `api` and `worker`. Metrics that matter: `jobs_submitted_total`, `jobs_completed_total{status}`, `job_duration_seconds`, `queue_depth`, `pool_size{lang,state}`, `worker_errors_total`.
- **Loki + promtail** for logs. JSON-structured logs from both Python services using `structlog`.
- **Grafana** with two pre-built dashboards committed under `deploy/observability/dashboards/`: *Submissions overview* and *Worker internals*.

This stack is one extra `docker compose up` — minimal effort, big payoff in the report.

---

## 12. Mapping to the brief

### Objective 1 — data model & storage
Postgres for `jobs` (relational, transactional updates fit the state machine). Redis is operational state, not the source of truth. The report describes the schema, the choice rationale (Postgres over Firestore: transactional status transitions, SQL filtering for the list endpoint), and notes that on GCP this would be Cloud SQL with an equivalent schema.

### Objective 2 — production deployment
Self-hosted on the dual-Xeon server, but the architecture is portable: every service runs in a container, configuration is via env vars, no host-specific assumptions. The report includes a "what changes for GCP" appendix showing the trivial mapping (Cloud Run for `api`/`web`, GKE for `worker` with privileged Docker access or swap to gVisor on Cloud Run gen2, Cloud SQL, Memorystore for Redis, Artifact Registry for images, Cloud Build instead of GH Actions).

### Objective 3 — final report
- Application description ✓
- Architecture diagram + component descriptions ✓
- Cloud-native maturity (3 axes):
  - **Containerization & orchestration**: every service containerized; the warm pool *is* a small orchestration system; runtime images decouple language toolchains from app code.
  - **Automation**: CI/CD on every push, declarative infra (compose files in git), images versioned in GHCR.
  - **Observability & resilience**: Prom/Loki/Grafana, structured logs, health checks, queue retries with dead-letter, container replacement on every job.
- SLA considerations:
  - Availability target: 99% (single-host honesty; HA story documented but not implemented).
  - Job timeout policy and behavior under overload.
  - Failure modes (Docker daemon crash, worker OOM, language image missing) and mitigations.
  - Known security limitations + gVisor upgrade path.

---

## 13. Milestones

Aligned with the intermediate deadlines from the brief.

| # | Deliverable | What's done |
|---|------------|-------------|
| 1 | Data model + storage | Postgres + Redis up, `POST /jobs` persists, `GET /jobs/{id}` reads back. No execution yet. |
| 2 | Deployment pipeline | All services dockerized, CI green, images pushed to GHCR, server runs the stack, jobs actually execute via the warm pool. |
| 3 | Final report | Architecture written, maturity assessment done, SLA section, demo rehearsed. |

---

## 14. Open questions / parking lot

- Should the catalog of languages be hard-coded or DB-driven? (Hard-code for v0.)
- WebSocket vs. SSE for live updates? (SSE — simpler, one-way is enough.)
- Do we need a `DELETE /jobs/{id}`? (Probably not for v0; add a retention sweeper instead.)
- Token rate-limiting? (Skip for v0; add nginx in front if it becomes a problem during the demo.)
