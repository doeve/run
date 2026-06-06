-- Schema for run. Applied automatically by the postgres container on first init
-- (mounted into /docker-entrypoint-initdb.d). Mirrors SPEC.md section 3.

create type job_status as enum
  ('queued', 'running', 'done', 'failed', 'timeout', 'crashed');

create table jobs (
  id             uuid primary key default gen_random_uuid(),
  language       text not null,
  source         text not null,
  stdin          text,
  timeout_ms     int  not null default 5000,
  memory_mb      int  not null default 256,
  status         job_status not null default 'queued',
  exit_code      int,
  stdout         text,
  stderr         text,
  runtime_ms     int,
  created_at     timestamptz not null default now(),
  started_at     timestamptz,
  finished_at    timestamptz
);

create index jobs_created_idx on jobs (created_at desc);
create index jobs_status_idx  on jobs (status);
