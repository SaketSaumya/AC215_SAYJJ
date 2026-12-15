# Frontend

**Owner:** everyone. Each component lead owns their panels and API module (table below).

React 19 + TypeScript + Vite, with Recharts for charts. The look comes from the Figma Make file *Performance Testing Platform Design*. The frontend only calls the coordinator's public API (`/api/v1/...`); it never calls agents-service or harness-service.

## Run it

```bash
# 1. coordinator with built-in stubs (no Gemini, no Docker needed)
cd src/coordinator-service && uv run python -m atlas_coordinator      # http://localhost:9000

# 2. frontend dev server (proxies /api, /readyz, /healthz to the coordinator)
cd src/frontend && npm install && npm run dev                         # http://localhost:3000
```

- Sign-in follows the coordinator's `ATLAS_AUTH_MODE` (read from `GET /api/v1/auth/config`):
  - `dev` (the default): sign in with any email. `dev@atlas.local` is the coordinator's seeded dev user, so campaigns created with curl or tests show up too. Other emails become separate users (`X-Dev-User`), and the password is not checked. **Settings → Act as admin** sends `X-Dev-Role: admin`.
  - `google`: the Login screen shows **Sign in with Google** (Google Identity Services, in Google's sign-in popup; the browser must allow popups opened by a click). The coordinator keeps the session in an HttpOnly cookie, so the frontend stores nothing; `GET /me` gives the user and role, and any `NOT_SIGNED_IN` answer returns to Login. The OAuth client accepts `http://localhost:3000`, so it works with the dev server on its usual port; with the consent screen in Testing, only its test users can sign in.
  - If the coordinator can't be reached, the frontend falls back to development sign-in.
  - `public/privacy.html` (served at `/privacy.html`, linked from Login) says what ATLAS stores about people who sign in. Google requires it to publish the OAuth consent screen; keep it in step with what the coordinator stores.
- To point the proxy at another coordinator, set `ATLAS_API_URL` (see `.env.example`).
- For faster stub campaigns, start the coordinator with `ATLAS_RUN_POLL_SECONDS=2 ATLAS_READINESS_POLL_SECONDS=2`.

Other commands:

```bash
npm run typecheck        # tsc
npm run build            # typecheck + production build into dist/
docker build -t atlas-frontend src/frontend
docker run --rm -p 3000:3000 -e ATLAS_API_URL=http://host.docker.internal:9000 atlas-frontend
```

In the container, nginx serves `dist/` and proxies `/api`, `/readyz` and `/healthz` to `ATLAS_API_URL` (default `http://coordinator:9000`, the coordinator's Compose service name). It looks the coordinator up again every 10 seconds through the container's own DNS server (read from `/etc/resolv.conf` at start-up), so restarting or rebuilding the coordinator never leaves the frontend pointing at an old address, and the same image works under Compose and with a plain `docker run`.

`ATLAS_DEV_USER_HEADER` and `ATLAS_DEV_ROLE_HEADER` set what nginx forwards as `X-Dev-User` and `X-Dev-Role`. By default it passes the browser's headers through, for development sign-in. Where the coordinator uses Google sign-in, set both to an empty value (`-e ATLAS_DEV_USER_HEADER= -e ATLAS_DEV_ROLE_HEADER=`) and nginx drops them.

## Screens and where their data comes from

| Screen | Live data | Mock or placeholder |
|---|---|---|
| Login | `GET /auth/config`; google mode: `GET /auth/nonce`, `POST /auth/google`; dev mode: `POST /auth/dev-login`. Sign out: `POST /auth/logout` | Account creation in dev mode (any email works) |
| Services | `GET /campaigns` grouped by target, plus `GET /targets`: capacity, trend (against the previous run of the same `endpoint`), status, regressions | none |
| New Test | `POST /campaigns`, then the request conversation (`/messages` answers, `NEEDS_INPUT` questions in the agent panel), validation, then the plan from `spec` + `field_sources`, then `POST /approve`. Editing a validated plan declines it and resubmits your values. *I'll set the targets* sends the workload's method, path, headers and JSON body (QuickPizza presets fill them) | The calibration ("find the limits") chart is illustrative. Git/image-upload/endpoint inputs are implemented; backend support and allowlists determine which can execute. |
| Live Run | `GET /campaigns/{id}` (phase, round, branch A/B), `/experiments`, `/events` (log and agent decisions), `/stop` (kill switch) | Per-second k6 time series (charts show one point per experiment) |
| Results | `/report`, `/experiments`, `/feedback`, `/stop-decisions`, `/policy-decisions`, `/deployments`, `/events`, `/history` (the planner's history from the MongoDB evidence store, History tab), JSON download | Per-endpoint breakdown, peak CPU/memory, recommendation diffs and expected gains |
| History | Every campaign with its estimate, evidence and plan origin; trends; comparison of two runs; activity log (key events from each campaign's events) | Commit and branch columns (needs git targets, so the image tag is shown) |
| Settings | Coordinator status (`/readyz`), signed-in user, admin kill switch (`PUT /admin/kill-switch`) | none |

The illustrative calibration chart is labeled **preview** and uses `src/lib/mocks.ts`. Other unsupported views display explicit placeholders; campaign measurements come from the API. These are active UI limitations, not unused code.

## Who owns what

| Area | Owner | API module | Panels |
|---|---|---|---|
| Campaigns, events, report, kill switches, sign-in, shell | Saumya | `src/api/campaigns.ts` | `src/panels/campaigns/` (event log, kill switch, events → agent decisions), `components/`, `screens/` |
| Request understanding and validation | Jiaqing (Remi) | `src/api/clarification.ts` | `src/panels/clarification/` (plan table and "why", what ATLAS understood, validation card, spec ↔ plan mapping) |
| Targets and provisioning | Akul | `src/api/provisioning.ts` | `src/panels/provisioning/` (target picker, sandbox status, deployments table) |
| Planning, experiments, runs | Lareina (Jiayu) | `src/api/experiments.ts` | `src/panels/experiments/` (planning status, live charts, experiments table) |
| Evidence, estimate, analysis, policy | Yuanke | `src/api/analysis.ts` | `src/panels/analysis/` (estimate, latency vs load, diagnosis, recommendations, decisions) |

When your backend contract changes:
- Update the shape in `src/api/types.ts` (it mirrors `atlas_coordinator/api/views.py` and the routers).
- Update your API module.
- Update your panels.

Draft shapes (planning, policy, runs, evidence, analysis) have mostly optional fields on purpose.

## Layout

```
src/
├── api/          client.ts (fetch + error envelope), types.ts, hooks.ts (usePoll, useEvents), one module per owner
├── components/   Atlas (mascot + globe mark, atlas.css), Layout (sidebar + offline banner), Icon, AgentPanel,
│                 AppearancePopover, ui.tsx (badges, cards, modal)
├── context/      Theme (4 papers + accessibility), Session (dev or Google sign-in), Toast, ApiStatus
├── lib/          router.ts (hash routes), campaign.ts (health/stage helpers), format.ts, mocks.ts
├── panels/       per-owner panels (see table)
└── screens/      Login, Home (Services), NewTest, LiveRun, Results, History, Settings, About
```

Routes use the URL hash, so deep links work on any static server: `#/`, `#/new`, `#/new/<campaign>`, `#/campaigns/<id>/live`, `#/campaigns/<id>`, `#/history`, `#/settings`, `#/about` (also shown before sign-in).

## Design

The look follows the team's sketch of the mascot: ink on notebook paper. `index.css` holds the shared pieces (lined
paper, hand-drawn card corners, marker buttons, highlighter navigation, squiggle underlines); every colour is a CSS
variable set by `ThemeContext` for the chosen paper (Notebook, Blueprint, Chalkboard, High contrast), including the
status colours `--atlas-ok`, `--atlas-warn` and `--atlas-bad`. Fonts: Kalam (headings, labels, buttons), Caveat
(handwritten notes), Nunito (body) and JetBrains Mono (numbers, code).

`<Atlas>` is the mascot, redrawn as SVG from the sketch (`public/brand/atlas-sketch.webp`). It takes the campaign's
health (`status`), an optional `strain` (0–1), `eyeOffset`/`eyeIntensity` (where it looks and how close the cursor is),
`eyesClosed`, `beams` (incoming traffic) and `interactive` (hover to smile, click to spin the globe). It reacts on the
sign-in page (follows the cursor, shuts its eyes while a password is shown, cheers on success), in the agent panel
(reads along while you type a description), on the live run (strains as p95 nears the target) and on the About page.
`xs`/`sm` sizes draw only the globe mark. All animation stops with **Reduce motion** or the system setting.

## Not done yet

- **Persistence:** with the Compose stack (or `ATLAS_STORE=database`) everything survives restarts; the coordinator's default in-memory store does not.
- **Live metrics:** the Executor doesn't stream k6 metrics yet, so live charts update once per experiment.
- **Uploads:** `Target.upload` exists in the contract, but there is no upload endpoint.
- **Tests:** there are no frontend tests yet (Vitest + Testing Library would fit this stack).

The layout adapts to the window rather than to a device list. Page gutters shrink with the width (`--page-x`,
`--page-y`), grids wrap by available room (`repeat(auto-fit, minmax(…))`) and wide tables scroll sideways inside
their card. Below 1200px the ATLAS Agent panel moves from beside the page to a compact strip above it (below it on
Live Run, where the page already shows the mascot). Below 900px the sidebar becomes a drawer opened from a top bar.
