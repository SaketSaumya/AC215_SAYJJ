# Run ATLAS locally and check a user journey

## Start the application

Use Docker Desktop (or Docker Engine with Compose v2), Git, and a desktop browser. From the repository root:

```bash
ATLAS_REQUEST_UNDERSTANDING=rules ATLAS_PLANNING=rules \
ATLAS_PROVISIONING=template ATLAS_ANALYSIS=rules ATLAS_STUB_SERVICES= \
./scripts/start_local.sh
```

The script prepares the Docker network, builds images, runs the one-shot migration service and waits for service health. Open `http://localhost:3000`; local development sign-in uses `dev@atlas.local` and any password. Swagger is at `http://localhost:9000/docs`.

```bash
docker compose -f infra/compose/docker-compose.yml ps -a
curl -fsS http://localhost:3000/readyz
```

`migrate` exits with code 0. The other services stay running. The browser accesses the API through the frontend proxy.

This no-key route uses rules/templates with real target provisioning and k6 execution. To enable Gemini, supply `GEMINI_API_KEY` through the existing optional `secrets/atlas.env` outside the repository and select the relevant Gemini modes. See the [Agents README](../../src/agents-service/README.md). The manual flow editor works without a model key.

## Primary flow: QuickPizza journey

1. Choose **New Test**. Select the approved QuickPizza image and its port, 3333.
2. Choose **User flow**, then **I'll write the steps**. Use **Load QuickPizza example** to populate login, recommendation, rating and ratings-list steps.
3. Review inputs, saved variables and checks. The login token is passed to later steps. Set one user and one journey for a small run.
4. Review the normalized plan and approve it. Check the target and run size before approval.
5. Watch Live Run, then inspect the final journey verdict, step counts, latencies and report in Results.
6. Return to History and reopen the campaign to confirm the saved result is available after navigation.

The editor's **Try it once** control is another route: it creates a one-user, one-journey trial and approves that trial. Results appear in the editor and History. **Ask ATLAS to fix step N** uses a configured Gemini backend for repair.

## Performance campaign

Without a model key, choose a small fixed-RPS performance test, select the QuickPizza **Home page · GET /** preset and provide SLO values explicitly. Review the specification, approve it and inspect the final measurements. Rules mode asks for missing details rather than guessing them from a generic description.

## Evidence and tests

### Recorded local walkthrough — December 3, 2026

Application source: `d56ead0db90c1f49c65d428dd5b3bc048b478ff4`. The four container images were rebuilt locally from the version containing the notebook-style UI, and run in an isolated Compose project, `atlas-ms4-docs`. All application services became healthy and the migration exited with code 0. MongoDB used host port 27117 because port 27017 was already occupied; internal connections still used `mongo:27017`.

A headless Chrome browser signed in with the development account, selected QuickPizza, loaded the four-step example, set one user and one journey, validated the plan and approved execution. Campaign `df3b3933-b7c4-4057-a25e-68132f0611e1` finished with `OBJECTIVE_REACHED`, `VALID` evidence and a **PASS** flow verdict. Each of the four steps succeeded once. The event record confirms target cleanup. The Results screen displayed the saved report, and selecting the PASS entry in History reopened that same campaign. The Coordinator reported an empty stub list; this run used template provisioning and real k6, with no model calls.

![Editable QuickPizza flow](images/local-flow-editor.png)

![Validated plan and review controls](images/local-flow-plan.png)

![Completed journey and per-step results](images/local-flow-results.png)

The [verification record](evidence/local-flow-20261203/verification.json), [readiness](evidence/local-flow-20261203/readiness.json), [report](evidence/local-flow-20261203/report.json) and [events](evidence/local-flow-20261203/events.json) come from this same campaign.

The [application design](application-design.md) links the original mockups and current screen flow. The [real-service report](user-flow-test-report.md) records local runs against five targets. [Sign-in verification](sign-in-verification.md) records the Google-authenticated deployment and browser checks.

The [backend report](backend-test-report.md) gives test commands. The [frontend test report](frontend-test-report.md) provides component, integration and Playwright commands and describes the browser evidence.

## Troubleshooting

- For an occupied database port, set `MONGO_HOST_PORT` or `POSTGRES_HOST_PORT` before startup. Internal database addresses stay the same.
- If provisioning reports a missing Gemini key, repeat the no-key command so `ATLAS_PROVISIONING=template` is applied.
- Inspect logs with `docker compose -f infra/compose/docker-compose.yml logs --tail=100 coordinator agents-service harness-service`.
- A fresh machine needs time to pull QuickPizza and k6 images. Pod/container status and logs distinguish downloads from execution failures.

Stop the local application while retaining database volumes:

```bash
docker compose -f infra/compose/docker-compose.yml stop
```

If using `COMPOSE_PROJECT_NAME` for isolated verification, keep the same value for startup, inspection and shutdown.
