# run

A small code-execution sandbox (online judge). Submit code over a REST API, it
runs in a throwaway hardened Docker container, you get the output back. Built for
the Cloud Computing course. See [`SPEC.md`](./SPEC.md) for the full design.

## Architecture

- **web** - React/Vite SPA (nginx serves it, proxies `/api` to the api).
- **api** - FastAPI. Two REST surfaces: `/api/v1/jobs` (submit/list/fetch) and
  `/api/v1/languages` (catalog). Persists jobs to Postgres, enqueues to Redis.
- **worker** - pops job ids from Redis, runs the code in a per-job Docker
  container (network off, dropped caps, non-root, cpu/mem/pids limits, wall-clock
  timeout), writes the result back to Postgres.
- **postgres** - the `jobs` table (source of truth). **redis** - the job queue.
- **runtimes/** - one small Alpine image per language (python, node, go, c).

## Run it locally

```bash
cp .env.example .env
./runtimes/build.sh            # build the language images once
docker compose up -d --build
# UI at http://localhost:8088
```

Submit a job by hand:

```bash
curl -s localhost:8088/api/v1/jobs -H 'content-type: application/json' \
  -d '{"language":"python","source":"print(sum(range(10)))"}'
# -> {"id":"...","status":"queued"}
curl -s localhost:8088/api/v1/jobs/<id>
```

## Deploy (dave-l)

The host nginx reverse-proxies `run.d3v.ninja` to the `web` container on
`127.0.0.1:8088`, with SSL from certbot. See [`deploy/`](./deploy/):
`deploy/nginx/run.conf` is the vhost, `deploy/deploy.sh` pulls + rebuilds.

CI (`.github/workflows/ci.yml`) runs tests on every push. A version tag triggers
`deploy.yml` on a self-hosted runner on dave-l, which runs `deploy/deploy.sh`.

## Tests

```bash
cd api && PYTHONPATH=src pytest -q
```
