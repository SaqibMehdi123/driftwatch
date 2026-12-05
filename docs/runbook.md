# DriftWatch Operations Runbook

## Topology

```
            ┌────────────┐
   HTTPS ──▶│  LB / CDN  │
            └─────┬──────┘
            ┌─────┴─────────────┐
        ┌───┴───┐           ┌───┴───┐
        │ api 1 │  ... N    │ api N │      stateless FastAPI replicas
        └───┬───┘           └───┬───┘
            └───────┬───────────┘
                ┌───┴────┐
                │Postgres │            single writer, migrations on boot
                └───┬────┘
            ┌───────┴─────────────┐
        ┌───┴────┐           ┌───┴────┐
        │worker 1│  ... N    │worker N│   claim via FOR UPDATE SKIP LOCKED
        └────────┘           └────────┘
                 │ sandboxed eval runs (docker backend in prod)
```

Everything is DB-coordinated: API replicas share nothing in-process
(rate limits and queue claims are DB-backed), so scaling is horizontal
replicas.

## Deploy

```bash
export DW_SECRET_KEY=...        # 32-byte hex
export DW_ADMIN_API_KEY=...
docker compose up --build -d    # 2 API + 2 workers + Postgres
curl -sf localhost:8000/ready
```

Migrations run automatically on boot (idempotent ledger table
`schema_migrations`). To run manually: `python -m driftwatch migrate`.

## Scaling

| Signal | Action |
|---|---|
| `driftwatch_jobs_queued` rising | add workers (`docker compose up --scale worker=8`) |
| API p99 latency rising | add API replicas |
| `driftwatch_jobs_dead` > 0 | inspect `jobs.last_error`, fix handler, requeue |
| events pending > 0 for hours | check webhook targets (delivery_error column) |

The DB queue comfortably serves thousands of users; the documented swap
path is Redis/Celery behind the same `JobQueue` port if job volume
outgrows Postgres.

## Monitoring

- `GET /metrics` - Prometheus text: orgs, active skills, runs,
  drift verdicts, queue depth, dead jobs, pending events, HTTP counters.
- `GET /ready` - readiness probe (DB round-trip).
- `GET /api/v1/admin/stats` (admin key) - JSON snapshot of the above.
- Logs are single-line JSON with `request_id`; pipe to any aggregator.

Alert on: `jobs_dead > 0`, `sla.breached` events, `errors_5xx` rate.

## Security posture

- Console accounts: email + password (PBKDF2-HMAC-SHA256, per-user salt,
  `DW_PASSWORD_ITERATIONS` rounds, default 240k); register/login are
  rate-limited per IP (`DW_AUTH_RATE_LIMIT_PER_MINUTE`, default 20/min).
- API tokens: SHA-256 hashes (peppered), org-scoped, revocable, scoped.
  Users create and revoke their own keys from the console
  (`GET/POST/DELETE /api/v1/tokens`); the plaintext is returned exactly once.
- Admin key: separate header, required for org provisioning and watch
  injection.
- BYOK model keys: Fernet-encrypted at rest (`DW_SECRET_KEY`-derived);
  decrypted only inside the worker process executing a run.
- Webhook deliveries: HMAC-SHA256 signatures (`X-DriftWatch-Signature`).
- Tenant isolation is enforced in the repository layer (every query is
  org-scoped) and covered by explicit cross-org tests.

## Backup / recovery

- `pg_dump` on a cron; the only state is Postgres.
- Queue rows are state: restore the DB and workers resume from
  `jobs` (stale claims auto-requeue after 5 minutes).

## Incident playbooks

**A provider ships a model update and nothing happens**
1. `GET /api/v1/watch/releases` - was the release seen?
2. If not: the feed endpoint is down; check `DW_EXTRA_FEED_URL` / the
   provider feed, then `POST /watch/simulate-release` to catch up.
3. If yes: `GET /api/v1/watch/triggers?status=breached` and check workers
   (`docker compose logs worker`).

**Drift storm (many majors at once)**
Usually a real provider regression: verify one failing case output via
`GET /runs/{id}/cases`, then decide: notify customers (events already
fired) or, if the evaluator itself is faulty, deactivate the affected
skills (`PATCH /skills/{id}`) rather than deleting data.

**Dead-lettered jobs**
`select * from jobs where status='dead'` - read `last_error`. To retry a
dead job: `update jobs set status='queued', attempts=0, run_at=0 where id=...`

## Data retention

`run_case_results` grows linearly with runs; archive runs older than 90
days by deleting rows (reports keep the aggregates). Rate-limit windows
self-clean hourly via the maintenance job.
