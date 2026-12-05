<div align="center">

# DriftWatch

**CI for agent skills — know the moment a model update breaks them.**

[![CI](https://github.com/SaqibMehdi123/driftwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/SaqibMehdi123/driftwatch/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000?logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.128-009688?logo=fastapi&logoColor=white)
![Tests](https://img.shields.io/badge/tests-265%20passing-2DA44E)

[Overview](#overview) · [Quick start](#quick-start) · [Architecture](#architecture) · [Console](#console) · [API](#api) · [Testing](#testing) · [Deploy](#deploy)

</div>

---

Agent skills pass evaluation today, then a provider ships a model update and they silently break. DriftWatch is the maintenance layer in between: it captures a **certified baseline** for every skill, watches **model release feeds**, re-runs baselines **inside an SLA window** when models change, and turns the difference into **signed drift reports, badges and alerts**.

Built on the AAIF `SKILL.md` + `evals/evals.json` conventions and compatible with the NVIDIA SkillEvaluator scoring philosophy (with/without-skill comparison across five dimensions). Evaluations run on **your own model keys** (BYOK) — correct incentives, light COGS.

![DriftWatch console](docs/screenshots/console-overview.png)

## How it works

```
 repo ──▶ ingest ──▶ draft suite ──▶ human approval ──▶ baseline run
                                                              │
 model release ──▶ SLA trigger ──▶ re-run fleet ──▶ drift engine ──▶ signed report
       ▲                                │                  │            │
    M4 watch                        M3 fabric           M5 drift    M6 reports
                                                            │
                                              alerts: webhooks / badges ◀── M7
```

A provider releases a new model → the new model degrades the skills → the drift engine catches it → a signed report and a red badge come out. That is the product.

## Highlights

- **Human-approved baselines** — a drafted eval suite never gates anything until a person reviews the cases (the CI principle, applied to agent skills)
- **SLA-bound re-runs** — every model release opens an SLA window; monitor fires on breaches
- **Statistical drift verdicts** — per-dimension deltas, z-test significance, flake filtering, two-strike policy
- **Signed attestations** — HMAC-SHA256 signed reports + embeddable SVG badges
- **Multi-tenant control plane** — org-scoped tokens, email+password accounts, DB-backed rate limits, webhooks
- **Production-shaped** — stateless API replicas, durable job queue (`FOR UPDATE SKIP LOCKED`), migrations on boot, Prometheus `/metrics`

## Quick start

```bash
# backend: API on :8000, worker, 227 tests
pip install -e ".[dev]"
make test
make demo

# console: seeded demo on :3000
python scripts/seed_dashboard.py     # demo data + demo account
make serve & make worker &
cd console && npm ci && npm run dev -- -H 0.0.0.0 -p 3000
```

Open `http://localhost:3000` and sign in with **Use the demo account**, or create your own (email + password — a free workspace is provisioned automatically).

> Deterministic drift out of the box: the mock model backend treats `claude-4-7` as degraded, so the seeded demo contains real major-drift verdicts, strikes and red badges — produced by the real pipeline, not fixtures.

## Architecture

Seven modules, one repo — backend at the root (Python/FastAPI), console in `console/` (Next.js 16, App Router, TypeScript strict, Tailwind v4).

| Module | Path | Responsibility |
| --- | --- | --- |
| M1 adapters | `driftwatch/m1_adapters/` | `SKILL.md` + `evals.json` parsers, GitHub port, repo ingestion |
| M2 suite | `driftwatch/m2_suite/` | deterministic AAIF suite drafting, human approval gate |
| M3 execution | `driftwatch/m3_execution/` | sandbox/model/vault ports, evaluator, run orchestrator, durable job queue |
| M4 watch | `driftwatch/m4_watch/` | release feeds, dedupe, SLA triggers, fan-out |
| M5 drift | `driftwatch/m5_drift/` | per-dimension deltas, z-test significance, flake filter, two-strike policy |
| M6 reporting | `driftwatch/m6_reporting/` | drift reports, compatibility matrix, SVG badges, HMAC attestations |
| M7 control | `driftwatch/m7_control/` | FastAPI, accounts + token auth, rate limiting, webhooks, `/metrics` |

```
driftwatch/
├── driftwatch/            # backend package (M1–M7)
│   ├── m1_adapters/ … m7_control/
│   ├── cli.py             # driftwatch init/check/report/watch/serve/worker/org
│   └── config.py          # 12-factor settings (DW_*)
├── console/               # web console (Next.js 16)
│   ├── app/               # App Router pages + auth + demo routes
│   ├── components/        # design system (ui.tsx, icons.tsx, palette.tsx)
│   └── tests/             # Vitest + React Testing Library
├── tests/                 # backend: 201 tests (unit + integration)
├── docker/                # Dockerfile.api / Dockerfile.worker
├── scripts/               # smoke.sh, seed_dashboard.py
├── docs/                  # runbook + screenshots
├── docker-compose.yml     # 2 API replicas + 2 workers + Postgres + web
└── .github/workflows/ci.yml
```

## Console

The console serves same-origin on `:3000` and proxies `/api/v1/*`, `/docs`, `/health` to the API tier — the browser never talks to the backend directly, and the admin key never reaches the client.

![Sign in](docs/screenshots/login.png)

- **Sign in / Create account** — email + password accounts (PBKDF2-hashed at rest); each login mints a revocable org-scoped session token. Raw API keys still work for power users.
- **Overview** — KPIs, 14-day run activity, drift feed, releases, system health
- **Skills** — fleet table with health chips; full draft → review → approve baseline workflow
- **Runs** — live queue with filters, per-case results and dimension scores
- **Drift** — verdict board with delta bars + skill × model compatibility matrix
- **Reports** — signed reports, inline attestation badge, embed snippet
- **Watch** — releases, SLA windows, simulate-release (drives the real M4 pipeline)
- **Settings** — account, plan usage, **self-service API keys** (create/revoke, shown once), webhooks, BYOK model keys
- **⌘K command palette**, collapsible sidebar, mobile drawer, skeletons, toasts

## API

REST under `/api/v1` (OpenAPI/Swagger at **`/docs`**). Auth: `Authorization: Bearer dwt_…` (org-scoped) or an email+password session.

```bash
curl -H "Authorization: Bearer dwt_…" \
  https://your-host/api/v1/drift
```

| Area | Endpoints |
| --- | --- |
| Accounts | `POST /auth/register` · `POST /auth/login` · `POST /auth/logout` · `GET /auth/me` |
| API keys | `GET /tokens` · `POST /tokens` · `DELETE /tokens/{id}` |
| Skills | `POST /skills/ingest` · `GET /skills` · `PATCH /skills/{id}` |
| Suites | `POST /skills/{id}/suite` · `GET /suites/{id}` · `POST /suites/{id}/approve` |
| Runs | `POST /runs` · `GET /runs` · `GET /runs/{id}/cases` |
| Drift | `GET /drift` · `GET /matrix` |
| Reports | `GET /reports` · `GET /reports/{id}` · `GET /reports/{id}/badge.svg` |
| Watch | `GET /watch/releases` · `GET /watch/triggers` · `POST /watch/simulate-release` |
| System | `GET /health` · `GET /ready` · `GET /metrics` (Prometheus) |

Full surface lives in the OpenAPI spec; every route is org-scoped and rate-limited (240 reads/min, 60 writes/min per token).

## Testing

```bash
make test                        # 227 backend tests (unit + integration)
make coverage                    # per-module coverage (core engines 90–100%)
make lint                        # ruff: clean
make smoke                       # live smoke: real server + worker over HTTP
cd console && npm test           # 38 console tests (Vitest + React Testing Library)
```

CI (`.github/workflows/ci.yml`) runs on every push and PR: Python 3.11/3.12 matrix + ruff + a 75% coverage gate, a live smoke job, and a console job (lint, `tsc --noEmit`, tests, production build). Integration tests cover a 40-skill fleet at scale, concurrent workers with no double-claims, and cross-org isolation.

## Deploy

```bash
export DW_SECRET_KEY=…           # 32-byte hex
export DW_ADMIN_API_KEY=…
docker compose up --build -d     # 2 stateless APIs + 2 workers + Postgres + web
curl -sf localhost:8000/ready
```

Migrations run automatically on boot (idempotent `schema_migrations` ledger). Scale workers with queue depth (`docker compose up --scale worker=8`); scale API replicas behind any load balancer. The only state is Postgres. Operational detail: alerts, scaling signals, backup and incident playbooks in [`docs/runbook.md`](docs/runbook.md).

## Security

- **Accounts**: PBKDF2-HMAC-SHA256 password hashes (per-user salt, 240k iterations); login/register rate-limited per IP; constant-time verification
- **API tokens**: SHA-256 hashes (peppered), org-scoped, revocable, per-token DB-backed rate limits
- **BYOK model keys**: Fernet-encrypted at rest, decrypted only inside the worker executing a run
- **Webhooks**: signed deliveries (`X-DriftWatch-Signature`, HMAC-SHA256) with retry via the outbox
- **Tenant isolation** enforced in the repository layer and covered by explicit cross-org tests

## Status

MVP scope per the product plan (Phases 0–3) is complete: the pipeline, console, accounts, self-service keys, CI and deploy artifacts above. Next per the roadmap: Stripe billing tiers, GitHub App ingestion for production repos, and the hosted Drift Report lead magnet. Repository is private during beta.

---

<div align="center">

Built as the reference implementation of the *skill drift maintenance layer* — validated, planned and executed as a production-shaped MVP.

</div>
