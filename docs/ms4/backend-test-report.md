# MS4 backend and API tests

## Test strategy

| Layer | What the suite checks |
|---|---|
| Coordinator unit tests | Workflow rules, planning history, authorization, and internal HTTP contracts. Timeout and connection-error tests verify that retries reuse the request body and idempotency key. |
| Agents unit tests | Request extraction, planning and critique, budget forecasts, provisioning proposals, flow drafting, and analysis. Gemini adapter tests supply fixed SDK responses and simulate provider failures. |
| Harness unit tests | Request validation, policy and budget enforcement, provisioning lifecycle, run admission and cancellation, and k6 result processing. |
| API tests | FastAPI requests through HTTPX cover public and internal routes, including schema and header validation, pagination, permissions, missing resources, conflicts, and provider failures. |
| Backend integration | The Coordinator calls the actual Agents and Harness ASGI apps with its production HTTP gateway and strict response validation. One campaign exercises request validation, approval, planning, endpoint registration, policy, execution, evidence, Gemini analysis, history, reporting, and cleanup. |

The three-service test uses in-memory Coordinator stores, a fake endpoint probe, the checked-in k6 metrics fixture, and a mocked Gemini SDK. It verifies that the same campaign, experiment, and run IDs survive the service calls, and that the 100 measured requests and the analysis finding reach the public API.

An API regression test found a crash when a request contained an invalid health-check path. The Coordinator now serializes the validator's error and returns the documented HTTP 422 envelope.

## Verified results

On December 2, 2026, the default suite passed **844 tests** on Python 3.13.3. The test command deselected 96 cases marked `database` or `docker`. Overall coverage was **88.98%**, with **91.02%** line coverage and **81.81%** branch coverage.

| Service | Package coverage | API coverage |
|---|---:|---:|
| Coordinator | 87.00% | 93.57% |
| Agents | 92.25% | 95.41% |
| Harness | 89.03% | 92.73% |

## Reproduce locally

From the repository root with Python 3.12 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-backend-test.txt
bash scripts/test_backend.sh
```

The script prints missing lines and branches, writes an HTML report to `backend-test-results/html/index.html`, and saves coverage XML and JUnit XML under `backend-test-results/`. The unified CI workflow runs the same script on push and pull request, includes disposable database tests, and uploads results as `backend-reports`. Local output stays under `backend-test-results/`. Coverage must reach 70% overall and 50% in each service package and each service's `api/` package. The original results above predate integration with the broader CI suite; its discovery also includes script and infrastructure tests. `requirements-backend-test.txt` delegates to the shared pinned CI dependency file. Coverage.py calculates the reported percentage from executed statements and branches.

The default suite uses no live Gemini credentials, external test targets, databases, or Docker daemon. Its local HTTP probe tests bind loopback ports. Run the optional database tests with disposable PostgreSQL and MongoDB instances and both `ATLAS_TEST_POSTGRES_URL` and `ATLAS_TEST_MONGO_URL` set as shown in the [Coordinator test fixture](../../src/coordinator-service/tests/conftest.py). The optional Docker tests require a running Docker Engine with Compose and the `nginx:alpine` and `grafana/k6:1.0.0` images.

```bash
python -m pytest -q -m database
ATLAS_DOCKER_TESTS=1 ATLAS_K6_TESTS=1 python -m pytest -q -m docker
```
