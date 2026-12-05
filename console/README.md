# DriftWatch Console (M7 — web tier)

Next.js 16 control-plane dashboard for DriftWatch: the "CI for agent skills"
product. Everything the browser needs is served same-origin from this app —
the FastAPI backend is only reachable through its proxy.

Design language: "quiet chrome" — white panels on a near-white canvas, 1px
borders, one accent color, status colors reserved for state, hierarchy from
typography and spacing (the Linear/Vercel/Stripe school). Inter + JetBrains
Mono, vendored in `app/fonts/`.

## Pages

| Route | What it shows |
|---|---|
| `/login` | Email + password sign-in / account creation (plus one-click demo account when seeded; raw API token for power users) |
| `/` | Overview: KPIs, 14-day run activity, drift feed, releases, system health |
| `/skills` | Fleet table with health chips; draft → review → approve baseline workflow |
| `/runs` | Live queue with filters + per-case results and dimension scores |
| `/drift` | Verdict board with delta bars + skill × model compatibility matrix |
| `/reports` | Signed reports, inline attestation badge, embed snippet |
| `/watch` | Model releases, SLA windows, simulate-release |
| `/settings` | Account, plan usage, self-service API keys, webhooks, BYOK keys |

App-wide: ⌘K command palette, collapsible sidebar (persisted), mobile drawer,
skeleton loaders, toasts.

## Development

```bash
npm ci
npm run dev          # http://localhost:3000 (proxies /api/v1 to the API tier)
npm test             # Vitest + React Testing Library
npm run lint         # eslint
npx tsc --noEmit     # strict type check
npm run build        # production build (standalone)
```

The dev server proxies `/api/v1/*`, `/docs`, `/health`, `/ready`, `/metrics`
to `DW_BACKEND_URL` (default `http://127.0.0.1:8000`). Set
`DW_DEMO_TOKEN_FILE` to enable the seeded demo account on the login page
(dev/demo only). Admin-only actions (simulate-release) go through a
server-side route so the admin key never reaches the browser.

## Tests

- `tests/api.test.ts` — API client: bearer auth, JSON serialization, error
  mapping, 401 handling
- `tests/format.test.ts` — time/number formatting helpers
- `tests/ui.test.tsx` — design-system kit (badges, pills, dimension bars,
  empty/error states)
- `tests/skills-page.test.tsx` — full skills workflow against a stubbed API:
  list + matrix, detail modal, case review, draft → approve → refresh
- `tests/login-page.test.tsx` — auth page: mode switch, login and register
  round-trips (token storage + redirect), error rendering, demo seam

## Production

`Dockerfile.web` builds the standalone server (~150 MB, non-root). Compose
runs it as the `web` service next to the API replicas.
