# Five local service evaluations

Yuanke's evaluation uses five independent upstream sample services: [Podinfo](https://github.com/stefanprodan/podinfo), [Ealenn Echo-Server](https://github.com/Ealenn/Echo-Server), [mendhak HTTP/HTTPS echo](https://github.com/mendhak/docker-http-https-echo), [jmalloc echo-server](https://github.com/jmalloc/echo-server), and [clue JSON Server](https://github.com/clue/docker-json-server).

Each service receives a capacity-estimation campaign and a separate request-journey campaign through ATLAS's frontend HTTP proxy, Coordinator, real agents/Harness, k6, PostgreSQL and MongoDB. Agents use rules/templates; no Gemini calls or cloud resources are used. Only local container copies are tested, not upstream public endpoints. The echo-service journeys are protocol/request sequences, not persistent shopping or booking transactions. JSON Server supplies the stateful create/read/update/delete journey.

## Results

| Service | Capacity search | Final journey |
|---|---|---|
| [podinfo](podinfo/README.md) | Passed through 1000 offered RPS; no upper bound | PASS 10/10 |
| [ealen](ealen/README.md) | Passed through 1000 offered RPS; no upper bound | PASS 10/10 |
| [mendhak](mendhak/README.md) | Passed through 1000 offered RPS; no upper bound | PASS 10/10 |
| [jmalloc](jmalloc/README.md) | Passed through 1000 offered RPS; no upper bound | PASS 10/10 |
| [json-server](json-server/README.md) | 950–1000 offered RPS SLO interval | PASS 10/10 |

All five corrected journeys passed (50/50). There are 32 measured capacity experiments, 5 final journey runs and one preserved initial Podinfo expectation failure. JSON Server exceeded the 50 ms latency SLO at 1,000 RPS; the other four targets did not exceed their SLOs within the 1,000 RPS ceiling. Full per-round measurements are in the individual reports and [machine-readable summary](summary.json).

## Conditions

- One target at a time receives load; each target has 0.5 CPU and 128 MiB memory.
- Capacity search starts at 50 RPS, doubles and bisects when usable passing/failing bounds exist, and is capped at 1,000 RPS.
- Each load experiment has 2 seconds of warmup and 10 seconds of measurement. The SLO is p95 latency at most 50 ms and error rate at most 1%.
- Budget: at most 16 experiments and 240 seconds of load-generator runtime per capacity campaign. Three consecutive PARTIAL samples trigger a stop rather than repeated uninformative measurements.
- Journeys use 2 users × 5 journeys each. Each step checks expected HTTP status; JSON-capable echo flows also check response fields and pass values between requests.
- Docker runs on Apple Silicon. JSON Server is an amd64 image under emulation; the others use native arm64. Short windows, CPU throttling, emulation and the shared local load generator affect results. These measurements do not establish production capacity or a cross-language performance ranking.

`environment.json` records the source commit, image digests, architecture and limits. `readiness.json` confirms real services with an empty stub list. Runtime timestamps are UTC.

## Reproduce

From the repository root, use the base Compose file with `infra/compose/docker-compose.evaluation.yml` and project `atlas-evaluation`. For the agents, set `ATLAS_PLANNER_DURATION_SECONDS=10` and `ATLAS_PLANNER_WARMUP_SECONDS=2`. For the Harness, allow only these test origins:

```text
http://podinfo:9898,http://ealen:80,http://mendhak:8080,http://jmalloc:8080,http://json-server:80
```

Start the target stack with `docker compose -f docs/ms5/evaluation/yuanke-20261214/targets.compose.yml up -d`. JSON Server needs an initial `/data/db.json` containing `{"posts":[]}` in its dedicated named volume before starting. Use the digests recorded in `environment.json` when reproducing mutable image tags.

```bash
python3 scripts/evaluate_five_services.py
```

The script skips folders with an existing saved report; choose a different `--output` directory for a fresh run. `--service` selects one target. Every campaign folder includes its submitted request, creation response, final state, report, experiment evidence and event log.

## Interpretation

A journey's PASS/FAIL comes from the report's flow verdict, not merely the campaign ending with `OBJECTIVE_REACHED`. A capacity claim requires usable evidence and passing/failing SLO bounds. Passing at 1,000 RPS means only that no SLO boundary was found within the configured ceiling. PARTIAL evidence is retained but is not a valid capacity bound. Request-definition mistakes and reruns are recorded separately.

The offered rate is the configured load; achieved throughput is listed separately in each report. Ealen achieved 969.6 RPS at 1,000 offered RPS. The local targets were started separately by Compose, so endpoint campaigns did not exercise ATLAS target creation or target-container cleanup. The `service.memory_mb: 256` field in experiment evidence is coordinator configuration metadata for these existing endpoints; the external target Compose configuration and environment manifest specify 128 MiB. Do not interpret that metadata field as a measured container limit.
