# MS4 frontend and system tests

These tests cover the React frontend, its exchange with the coordinator API, and the whole application in a browser. The backend and API tests are described in the [MS4 backend test report](backend-test-report.md).

## Test strategy

| Layer | Tool | What the suite checks |
|---|---|---|
| Unit and component tests | Vitest, React Testing Library, jsdom | The API client: error envelope, FastAPI validation messages, network failures, sign-out on an expired session, uploads. The polling hooks: loading, errors, refresh, the event cursor, and stopping on unmount. The theme, toast and coordinator-status contexts, and the shared UI states and formatters. |
| Screen tests | Same | The whole app rendered at a route, with routing, sign-in and layout. Services, History, Results (every tab), Live Run, Settings and About (also before sign-in) in their loading, error, empty and offline states. The theme tests cover the redesign's themes and the migration of themes saved before it. The New Test flow: choosing a source, filling targets from a description, creating, reviewing and approving the plan, and showing a failed creation. |
| Frontend ↔ backend integration | Vitest, a real coordinator | The frontend's own `src/api` modules call a coordinator started for the test (in-memory store, built-in agent and harness stubs). A capacity campaign runs from creation through approval to the final report. The suite reads every endpoint the Results screen uses, pages the event log, and checks sign-in and the 404, 409, 422 and 403 errors. A refused connection is reported as an offline coordinator. |
| System (end to end) | Playwright, Chromium, Docker Compose | A browser drives the application started with `scripts/start_local.sh`: frontend, nginx, coordinator, agents-service, harness-service, PostgreSQL, MongoDB and k6. A user signs in, describes a test on the pre-approved QuickPizza image, approves the plan, watches Live Run, and reads the capacity in Results and History. Four further tests inject an unreachable coordinator, a failing campaign list, an empty account and an unknown campaign with `page.route`. |

The screen tests answer from responses recorded from a real coordinator: one finished capacity campaign and one awaiting approval, in `src/frontend/tests/fixtures`. For every recorded endpoint (26 in all), the integration suite fetches the same endpoint from the live coordinator. It checks that every field of the recording, at any depth, still exists. If a field the screens read is renamed or removed, that check fails, so the screen tests cannot keep passing against outdated recordings. Renaming one nested field, `estimate.capacity.point_rps`, in a recording makes the check fail, as intended. New fields do not fail the check, and neither do keys that are data rather than structure (field sources, headers, event payloads). The four older logic tests in `src/frontend/tests/*.test.mjs` still run under `node --test`.

## Findings

- **Development sign-in shows a doubled email address.** Signing in as `ada@example.com` shows `ada@example.com@atlas.local`. The frontend sends the typed email as `X-Dev-User` (`SessionContext.signIn`). The coordinator treats that header as a user id and derives the email as `<id>@atlas.local` (`current_user` in `api/deps.py`), ignoring the email in the dev-login body. The integration suite records this as an expected failure (`it.fails`), which will report once the issue is fixed. Google sign-in is not affected.
- **The rule-based request understanding needs the request spelled out.** Without a Gemini key, "Let ATLAS decide" with only a generic description stops at *Needs your input* and asks for the method, path and SLOs. The browser test therefore fills the SLOs from a description and chooses the QuickPizza *Home page · GET /* preset, as a user would.

## Verified results

On December 3, 2026, on macOS with Node 22.19, after merging the frontend redesign from `main`:

| Suite | Command | Result |
|---|---|---|
| Unit, component and screen tests | `npm run test:coverage` | **55 passed** |
| Older logic tests | `npm run test:logic` | 17 passed |
| Integration | `npm run test:integration` | **15 passed**, 1 expected failure (the sign-in finding), in about 4 s |
| System, in Chromium | `npm run test:e2e` | **5 passed**. The campaign ran on real k6 in 3.2 minutes: 6 experiments, QuickPizza `GET /` held at least 1000 rps, the platform's default load limit. |

Frontend coverage from the unit, component and screen tests:

| Lines | Statements | Branches | Functions |
|---:|---:|---:|---:|
| **62.86%** | 59.75% | 52.58% | 48.68% |

Coverage is measured over every file in `src/frontend/src`, except the entry point and type declarations. `npm run test:coverage` fails below 50% for lines or statements, the same threshold as the backend. The user-flow editor (`src/panels/flow`) has the lowest coverage, because its model is tested by the older `node --test` tests, which Vitest does not count.

`npm run typecheck` checks the application and, through `tsconfig.test.json`, the tests and their configs. The production build (`npm run build`, also run in the Docker image) checks only the application, so a type error in a test cannot break the frontend image.

## Reproduce locally

From `src/frontend` with Node 22:

```bash
npm ci
npm run test:coverage        # report in coverage/index.html, JUnit in frontend-tests.xml
npm run test:integration     # starts the coordinator with uv on port 9123
```

The integration suite needs [uv](https://docs.astral.sh/uv/). To use a coordinator that is already running, set `ATLAS_TEST_COORDINATOR_URL`.

For the system tests, start the application and install the browser once:

```bash
ATLAS_PROVISIONING=template bash ../../scripts/start_local.sh   # without a Gemini key
npx playwright install chromium
npm run test:e2e                                                 # report in playwright-report/index.html
```

If port 27017 is already used by a local MongoDB, prefix the start command with `MONGO_HOST_PORT=27018`. `E2E_BASE_URL` points the tests at another deployment. The four error-state tests also pass against the Vite dev server (`npm run dev`), because they intercept only API paths. The HTML report includes a screenshot of each step of the main flow.

GitHub Actions runs the three suites from [`frontend-tests.yml`](../../.github/workflows/frontend-tests.yml), which `ci.yml` calls on every push and pull request, and uploads the coverage, JUnit and Playwright reports. The `CI passed` job, which the GKE deployment waits for, requires all three suites to pass, so a failing frontend suite stops a deployment of that commit. CI has no model keys, so its Compose stack uses rule-based agents with the agent and harness stubs, as in the container smoke test, and a campaign finishes in seconds. Locally, the same browser test runs on real k6.
