# Agentic Experimentation Platform (working name: NextRun)
### Revised full proposal — ML + Systems workloads, 5-person team, AC215 stack

*Draft for review, 2026-09-27. MS1 (Statement of Work) is due 09/29 — Appendix A is a paste-ready SOW. This revises the friend's `proposal.pdf`; §0 lists exactly what changed and why.*

---

## 0. Read this first

### 0.1 What I changed from the friend's draft

The friend's draft has a good instinct (one workflow — Specify → Run → Track → Compare → Analyze → Iterate — for both ML and systems experiments) but as written it would struggle at almost every milestone. Everything worth keeping is kept; the rest is replaced.

| Friend's draft | Problem against the course requirements | This proposal |
|---|---|---|
| "Researchers, engineers, students" across many fields | No specific user (guidelines §1, §5 "vague problem") | **ML application teams** — like AC215 teams — who must tune a model *and* prove their serving system meets a latency target, on a small cloud budget |
| References ClearML, Aim, Dify, MS Agent Framework | No gap stated; "a new interface is not enough" | Named competitors and research prior art, a stated gap, and an honest overlap rating (§2.4) |
| **No trained model** anywhere | Fails MS3 ("≥1 training run logged and reproducible") and MS5 (automated retraining, gated deployment) | **Two meta-learned surrogates** — one for ML experiments, one for systems experiments — trained on Vertex AI, tracked in W&B, retrained behind a promotion gate |
| Both workloads = "run, track, compare" | That is what ClearML/Aim/k6 already do; no ML challenge | **Budgeted experiment design**: the trained model proposes the *next* config or load level, so fewer runs answer the question |
| "Upload code base" | Executing user code = arbitrary code execution | Code is **read-only RAG context**, never executed in the MVP |
| Web links | SSRF and prompt-injection surface | Allowlisted fetcher with size limits; stretch feature |
| Streamlit / Gradio | Not the course frontend | **Next.js/React** (`frontend-react`, as in cheese-app-v2) |
| MLflow | Course uses W&B | **W&B** |
| S3 / MinIO | Course is GCP | **GCS** |
| Pinecone / pgvector | Course uses ChromaDB | **ChromaDB** container + `gemini-embedding-001` |
| OpenAI / Anthropic / Llama; LangChain / LlamaIndex / MS Agent Framework | Not the course path; more agents ≠ depth | **Gemini on Vertex AI** with native function calling (course "Agents" tutorial) inside an explicit state machine |
| Redis / RabbitMQ | Not in the course; unnecessary | **Postgres job table** + worker containers (K8s Deployments/Jobs, as in the course's `vector-db-loader` Job) |
| Kubernetes named only | No deployment path | **Pulumi → Artifact Registry → GKE**, exactly the course's `deploy_images` / `deploy_k8s` flow |
| No data, evaluation, ethics, or milestones | MS1 rejects proposals without Data Sources and Scope | All added |

### 0.2 Honesty notes

- **Scope was the risk I flagged last time**, and you've asked for both workloads. With five people it is feasible *because* the two workloads share one core (orchestrator, RAG, agent, surrogate service, UI) and differ only in the runner and the pretrained model. §10 gives the cut order if time runs short.
- **Prior art exists on both sides** (§2.4): AgentHPO, MLCopilot, LLAMBO for ML; LLM4Perf (ICSE 2026), RL-based adaptive load testing, and k6's AI features for systems. The claim here is a *specific division of labor plus a reproducible evaluation plus a deployed retrain-and-gate loop* — a combination contribution, not a new algorithm. Read those papers before MS1.
- **Datasets are public, but two need a check** (Appendix C): the Alibaba trace's load values are normalized and its response-time statistic is not spelled out in the page I read; the DeepPerf CSV layout was not documented on its README.
- I drafted this; the team must be able to defend every choice without me (the course requires every member to answer on every component).

---

## 1. Summary and problem statement

**Problem statement (SOW-ready):** ML application teams on small cloud budgets must both choose good model configurations and verify that their serving system meets a latency target, but every experiment costs compute and time and existing tools only log results or search inside a hand-defined space. We build and deploy an agentic platform whose trained models propose the next experiment — the next model configuration or the next load level — while an LLM grounds the specification in the user's own documents, explains each decision from measured data, and is verified against that data.

**Two workloads, one workflow.** A user creates a workspace, uploads documents (papers, READMEs, OpenAPI specs), and starts an experiment:

- **ML experiment:** find a strong model configuration on a dataset in as few trials as possible.
- **Systems experiment:** find the highest load a service sustains within a latency SLO (its "knee"), and explain the bottleneck, in as few load-test runs as possible.

Both run the same loop: `SPECIFY → VALIDATE → SUGGEST → RUN → UPDATE → EXPLAIN → DECIDE`, with a dashboard that tracks and compares runs against baselines.

**Out of scope:** a coding agent; executing user-supplied code; load-testing services the user does not own.

---

## 2. Problem Motivation (guideline §1)

### 2.1 Specific user
A **student or small-team ML application builder** — the situation every AC215 team is in. They train a model, wrap it in an API, deploy it, and must show it scales, on a fixed credit budget and a fixed deadline.

### 2.2 Unmet need
- *ML side:* deciding which configuration to try next when each trial is expensive, without hand-defining a search space.
- *Systems side:* finding where a service breaks — the load at which latency exceeds the target — without running dozens of load tests, and understanding *why* it breaks.

### 2.3 Consequence of inaction
Wasted credits and time on predictably poor trials; search spaces defined too narrow (missing the good region) or too wide (wasting the budget); services shipped with an unknown capacity limit and discovered to fail in front of users (for this course: at the MS5 scaling demo).

### 2.4 Closest existing solutions and the gap

| Solution | What it does | Gap relative to this proposal |
|---|---|---|
| **ClearML, Aim, W&B** | Track/visualize experiments; pipelines; classical HPO sweeps | Log and search inside a fixed space; no systems workload; no document grounding |
| **Optuna** | Numeric HPO (default TPE sampler) | Context-blind; requires a predefined space; ML only |
| **LLAMBO** ([OptunaHub](https://hub.optuna.org/samplers/llambo/)) | LLM-enhanced Bayesian optimization; zero-shot warm-start | The LLM makes numeric choices; no trained meta-surrogate; ML only |
| **AgentHPO** ([arXiv](https://arxiv.org/abs/2402.01881)) | LLM Creator/Executor agents iterate on trial history | LLM-driven numeric choices; research code, not a deployed multi-user system |
| **MLCopilot** ([via survey](https://arxiv.org/html/2411.10478v2)) | Retrieves past experiences so an LLM recommends hyperparameters | Retrieves past experiments, not the user's own documentation |
| **Meta-learned HPO surrogates** ([Deep Ranking Ensembles](https://github.com/releaunifreiburg/deeprankingensembles), [MALIBO](https://github.com/boschresearch/meta-learning-likelihood-free-bayesian-optimization)) | Open-source, LLM-free cross-task transfer | Need a predefined space; no language interface |
| **k6 / Locust / JMeter** | Generate load and report latency/throughput | The user decides every load level; no model of the curve. k6 reportedly added AI-assisted workflows in 2026 aimed at script authoring and correlation (from search summaries of [this comparison](https://dev.to/qainsights/jmeter-vs-k6-vs-locust-in-2026-which-load-testing-tool-should-you-pick-366f) — **confirm in k6's release notes**), which is not experiment design |
| **RL-based adaptive performance testing** ([arXiv 1908.06900](https://arxiv.org/pdf/1908.06900), [arXiv 2007.12094](https://arxiv.org/pdf/2007.12094)) | Learn a policy that generates stress tests to find a breaking point | Trained per system with many runs; no pretrained cross-service prior; no language layer |
| **LLM4Perf** ([arXiv 2512.16070](https://arxiv.org/abs/2512.16070), ICSE 2026) | LLM as a sampler for performance modeling of configurable systems; prunes the configuration space using documentation | Closest prior art on the systems side. Configuration-option sampling, not load-level selection; LLM makes the sampling decisions; no deployed platform |

**The gap we claim, and its limits:**
1. **Division of labor.** Existing LLM approaches put the LLM in charge of numeric choices; existing meta-learned models have no language interface. Here the **trained surrogate proposes numbers** (next config, next load level) and the **LLM specifies, explains and is verified**, with an uncertainty-gated fallback to a classical method.
2. **One platform for both experiment types**, sharing a meta-learning approach: tasks are *datasets* on the ML side and *microservices* on the systems side.
3. **Grounding in the user's own documents**, with citation-verified fields, and an empirical comparison against LLM-only baselines on public data.
4. **Deployed retrain-and-gate loop** on GCP.

**Honest overlap rating:** research-literature overlap **MEDIUM-HIGH** on both sides; product overlap **LOW-MEDIUM**. The guideline requires a *substantive* gap. Ours is a combination-and-evaluation gap; the defense is the empirical question — *what should the LLM do versus the trained model, and does the split beat either alone?* — answered with reproducible benchmarks. If the ablations say it doesn't help, the result is still valid and the system still works.

### 2.5 Course concepts and beyond
- **Course:** Docker/Compose, DVC, RAG (chunk → embed → load into ChromaDB), LLM agents with function calling, W&B, Vertex AI custom training, Vertex AI Pipelines and Model Registry, Cloud Run, FastAPI + React, pre-commit + pytest + GitHub Actions, Pulumi, Kubernetes scaling.
- **Beyond the course:** meta-learning for few-shot surrogate modeling (neural-process style), Bayesian-optimization acquisition functions, uncertainty calibration, open-loop load generation (avoiding coordinated omission), queueing-theory-shaped latency curves, benchmark methodology (regret, average rank, paired comparisons).

### 2.6 Societal and ethical implications, and mitigations

| Risk | Mitigation (each is testable in CI) |
|---|---|
| **The load generator could be abused as a denial-of-service tool** | Load only against (a) our sandbox targets or (b) endpoints that pass **ownership verification** (token served at `/.well-known/nextrun.txt`); hard caps on requests/sec, run duration, and daily load-minutes per workspace; global kill switch; caps enforced in `runner-sys`, never delegated to the LLM |
| Hallucinated search space or workload spec misleads the user | Typed schemas; every field cites a retrieved chunk; verifier rejects unsupported fields; wide-default fallback when evidence is missing |
| Prompt injection via uploaded documents or links | Retrieved text is data, never instructions; output is schema-constrained; no tool call is driven by document text; URL ingestion is stretch, allowlisted, size-limited |
| Arbitrary code execution | Uploaded code is read-only RAG context; trials run only from fixed templates or oracles in resource-limited containers |
| Over-reliance / deskilling | Every recommendation shows rationale and evidence; the user can override |
| Privacy | Per-workspace isolation; documented deletion; no training on user documents |
| Benchmark bias | Models are trained on tabular OpenML-derived tasks and Alibaba production microservices; the UI states that other domains are out of scope |
| Cost runaway | Per-workspace budgets, GCP budget alerts, teardown discipline |

---

## 3. Technical Requirements (guideline §2)

**Central challenge, ML workload (technical):** *few-shot transfer with calibrated uncertainty* — after 0–20 trials on a **new** task, predict which configurations are good using a surrogate meta-trained on other tasks, and know when not to trust it.

**Central challenge, systems workload (technical):** *few-shot curve completion from noisy, mismatched data* — after 2–6 load-test runs on a **new** service, predict the latency-vs-load curve and the load at which p95 crosses the SLO, using a prior learned from tens of thousands of production microservices. The pretraining data is noisy (organic production traffic, normalized load), and validity must be shown on controlled load tests.

**Central challenge (conceptual):** *defining a good answer when none is unique.* For systems, "saturation" is ambiguous, so we fix an operational definition: **SLO-limited capacity = the highest offered load at which p95 latency ≤ SLO and error rate ≤ ε**, reported alongside the throughput plateau. For explanations, we use measurable proxies: faithfulness (claims match logged numbers) and correctness on bottlenecks injected by construction.

**Agentic difficulty:** a stateful loop with dependent tool calls, trial failures and timeouts to recover from, and verification of every LLM output against a schema and the trial log — implemented as an explicit **state machine** (§6.3), not a free-form multi-agent swarm.

**MS1 minimum-complexity components (two or three required):**
- ✅ *Large or heterogeneous data:* ~6.35M tabular HPO evaluations, Alibaba microservice traces (~3 GB/hour compressed for the response-time table), unstructured documents.
- ✅ *Scalability:* concurrent multi-user experiments, load generators as autoscaled workers on GKE (demonstrated at MS5).
- ✅ *Complex models challenging to train:* two meta-learned surrogates (moderate difficulty; we do not overclaim).
- ❌ *Computationally expensive inference:* not claimed.

---

## 4. Simplest Appropriate Design (guideline §3)

### 4.1 Baseline ladders — each step must earn its place by measured gain

**ML workload**

| Level | System |
|---|---|
| L0 | Random search |
| L1 | Optuna TPE (default) |
| L2 | GP Bayesian optimization, no meta-learning |
| L3 | **Meta-learned surrogate** (ours) |
| L4 | L3 + LLM specification / explanation / verification (ours) |
| Ablation A | LLM-only numeric proposals (LLAMBO sampler; AgentHPO-style prompting) |
| Ablation B | L3 with the LLM proposing the numbers instead of the surrogate |

**Systems workload**

| Level | System |
|---|---|
| S0 | Fixed ramp (e.g., 10 evenly spaced load levels) |
| S1 | Bisection on load until the SLO crossing is bracketed |
| S2 | GP / isotonic regression with active sampling, no pretraining |
| S3 | Parametric queueing-shaped curve fit (e.g., an M/M/1-style form) |
| S4 | **Pretrained curve model** (ours), few-shot conditioned on observed runs |
| S5 | S4 + LLM workload specification, bottleneck explanation, verification (ours) |

**Stop rule:** if L3 does not beat L1/L2 (or S4 does not beat S2/S3) at small budgets on held-out tasks, we stop at the simpler system and report it. Per the guideline, a simple solution to a substantive problem is a good outcome.

### 4.2 Candidate model families (compared and tracked in W&B at MS3)
- **ML surrogate:** (1) pooled gradient-boosted regressor (warm-start ranking), (2) deep-ensemble MLP, (3) deep-kernel GP with few-shot adaptation.
- **Systems curve model:** (1) parametric fit with learned parameter prior, (2) DeepSets/neural-process curve completion, (3) small Transformer over context points.

Winners are selected on meta-validation tasks, not test tasks. Both are small and **trainable on CPU**; a T4 is optional (§10).

### 4.3 Justification for each component

| Component | Problem it solves | If removed |
|---|---|---|
| RAG over uploaded docs (ChromaDB) | Search space and workload spec come from evidence | Wide default space / user writes the spec |
| Trained surrogates | Cross-task / cross-service prior; fewer runs | Falls back to TPE / bisection |
| Gemini, three bounded roles | Docs → typed spec; explanation; intent parsing | User writes the spec; no rationale |
| Verifier | Blocks unsupported fields and unfaithful explanations | Hallucinations reach the user |
| Uncertainty gate | Avoids trusting a surrogate out of distribution | Confidently wrong recommendations |
| Postgres | Relational queries over trials, targets, docs | (Only non-course service; see §4.4) |
| Runners as separate workers | Isolation, scaling, resource limits | API blocks on long jobs |
| Retrain-and-gate pipeline | Keeps models current; MS5 requirement | Static models |

### 4.4 Deliberately not built, and the one addition
- **No multi-agent framework** (the draft lists MS Agent Framework, LangChain, LlamaIndex): one deterministic state machine with bounded LLM calls is simpler, testable and cheaper.
- **No custom experiment tracker to rival ClearML/Aim**: the trial store exists to feed the models and the compare view.
- **No LLM fine-tuning**: the trained models are the surrogates; PEFT is unjustified by any measured need.
- **No arbitrary code execution; no third-party load testing.**
- **One addition beyond what the course teaches: Postgres** (deployed as a container, like ChromaDB). It is needed for concurrent multi-replica access at MS5; SQLite on a single disk would break when the API scales out.

---

## 5. Data (MS1 mandatory section)

### 5.1 ML workload

| Source | Description | Access | Role |
|---|---|---|---|
| **[HPO-B](https://arxiv.org/abs/2106.06257)** (v3) | Meta-datasets from OpenML: 16 search spaces, 101 datasets, ~6.35M evaluations; predefined meta-train / meta-validation / meta-test splits; 5 fixed seeds per test task | Verified direct download: `wget https://github.com/sebastianpinedaar/hpo-data/raw/refs/heads/main/hpob-data.zip?download= -O hpob_data` (also Hugging Face `Sebastianpinar/hpob`). JSON: search space → dataset → `X`, `y`. Repo [machinelearningnuremberg/HPO-B](https://github.com/machinelearningnuremberg/HPO-B), MIT | Meta-training; offline benchmark |
| **HPO-B surrogates** | XGBoost surrogate per (search space, task) | [saved-surrogates.zip](https://github.com/sebastianpinedaar/hpo-data/raw/refs/heads/main/saved-surrogates.zip?download=) | Oracle so live "runs" are instant and reproducible |
| **[OpenML](https://www.openml.org/)** | Open datasets, tasks, runs with hyperparameters; API | API | Stretch "Real Mode" |
| **RAG corpus** | Algorithm docs and papers, e.g. [Tunability of hyperparameters](https://arxiv.org/pdf/1802.09596) (confirm coverage) | PDF/MD | Grounds the search-space specification |

### 5.2 Systems workload

| Source | Description | Access | Role |
|---|---|---|---|
| **[Alibaba cluster-trace-microservices v2022](https://github.com/alibaba/clusterdata/tree/master/cluster-trace-microservices-v2022)** | 13 days of runtime metrics for ~20K microservices. The **MSRTMCR** table has, per microservice at 60-second granularity, call rates (`consumerRPC_MCR`, `providerRPC_MCR`, `HTTP_MCR`, calls/sec, **max-min normalized 0–1**) and response times (`consumerRPC_RT`, `providerRPC_RT`, `HTTP_RT`, milliseconds, **not normalized**), plus database/cache read/write RTs | Verified: `bash fetchData.sh start_date=0d0 end_date=1d1` (format `${day}d${hour}`) downloads chosen intervals; ~3 GB per hour compressed for MSRTMCR; full trace ~2 TB. **No license text on the page I read — cite and check terms** | Pretraining: each microservice is a **task**; (normalized load → response time) pairs are the curve |
| **Sample targets** (we write) | 3–4 small containerized FastAPI services with tunable knobs and **injected bottlenecks** (CPU-bound, pool-limited, downstream-latency-bound) | In repo | Ground-truth validation on real load tests; demo targets. Ground truth is by construction — this is test infrastructure, not a dataset we label by hand |
| **Stretch: [DeepPerf](https://github.com/DeepPerf/DeepPerf) data, [Jamshidi ASE'17](https://github.com/pooyanjamshidi/ase17) data** | Configuration → performance measurements for 11 configurable systems (Apache, x264, SQLite, …); Jamshidi's data spans environments (hardware/workload/version); ASE'17 repo is MIT | GitHub `Data` / `data` folders | Optional: config-option performance transfer for service knobs |
| **RAG corpus** | FastAPI/uvicorn/gunicorn tuning docs, OpenAPI specs of the sample targets, user uploads | PDF/MD/JSON | Grounds the workload specification and bottleneck explanations |

### 5.3 Data challenges and plan
1. **HPO-B columns are unnamed numeric vectors.** Recover parameter names and bounds from the paper appendix / OpenML flow metadata; drop spaces we can't recover from the search-space evaluation (keep for meta-training).
2. **Alibaba load is normalized and the RT statistic (mean vs. percentile) is not stated on the page I read.** Read the trace README; learn curve *shape* in relative-load space; in live runs normalize by the largest load tested so far; treat "predicted p95" as approximate until validated. If the prior doesn't beat S2/S3 on real sample targets (Gate G2-sys), report that and keep the simpler methods.
3. **Production-to-lab domain shift** (organic traffic vs. controlled open-loop tests). Validate on sample targets with dense-sweep ground truth.
4. **Volume.** Start with 2–6 hours of MSRTMCR (roughly 6–18 GB compressed), sampled to per-service windows; version with DVC → GCS.
5. **Metric scales differ across tasks.** Per-task normalization; report normalized regret / average rank / knee error.
6. **Live data is tiny.** Live trials mainly exercise the retrain pipeline; the honest retraining signal in the MVP is meta-validation tasks streamed in as "new" tasks.

---

## 6. Architecture on the AC215 stack

### 6.1 Repository layout (mirrors the course tutorials)

```
nextrun/
├── src/
│   ├── frontend-react/        # Next.js/React, DataService.js   (cheese-app-v2)
│   ├── api-service/           # FastAPI :9000, api/routers/*, orchestrator
│   ├── vector-db/             # ChromaDB + vector-db-cli: chunk → embed → load
│   ├── surrogate-service/     # serves ml-surrogate + sys-curve models
│   ├── runner-ml/             # ML trial worker (oracle mode; Real Mode stretch)
│   ├── runner-sys/            # k6 load worker + guardrails
│   ├── sample-targets/        # FastAPI targets with knobs and injected bottlenecks
│   ├── data-pipeline/         # hpob/, alibaba/, preprocess (DVC-tracked)
│   ├── model-training/        # package/trainer/task.py for Vertex AI custom jobs
│   └── workflow/              # Vertex AI Pipelines: cli.py --pipeline → pipeline.yaml
├── deployment/                # Pulumi in a container: deploy_images/, deploy_k8s/
├── tests/{unit,integration,system}/
├── .github/workflows/         # ci.yml (build → lint/unit/integration/system → summary), cd.yml
├── .pre-commit-config.yaml    # black, flake8, whitespace, yaml
├── docker-compose.yml         # one command: docker compose up
└── secrets/                   # outside git, as in every course tutorial
```
Every service has its own `Dockerfile` and `docker-shell.sh`, `pyproject.toml` managed with `uv` (MS2 requirement).

### 6.2 Logical architecture and course-stack mapping

```mermaid
flowchart LR
    U([User: ML app builder]) -->|HTTPS| ING[Nginx Ingress]
    ING -->|"/"| FE["frontend-react<br/>Next.js :3000"]
    ING -->|"/api-service"| API
    FE -->|REST + streaming| API

    subgraph CORE["Core services - same layout as the AC215 cheese-app"]
        API["api-service<br/>FastAPI :9000<br/>routers + orchestrator"]
        SUR["surrogate-service<br/>ml-surrogate + sys-curve"]
        VDB[("vector-db<br/>ChromaDB :8000")]
        PG[("postgres<br/>experiments, trials, docs")]
    end

    API --> SUR
    API --> VDB
    API --> PG

    subgraph WORK["Workers"]
        RML["runner-ml"]
        RSYS["runner-sys<br/>k6 + guardrails"]
    end
    RML -->|claim jobs| PG
    RSYS -->|claim jobs| PG

    RSYS -->|open-loop load| ST["sample-targets<br/>sandbox namespace"]
    RSYS -.->|verified targets only| EXT[("User's own HTTPS service")]

    subgraph GCP["GCP managed services"]
        GEM["Vertex AI<br/>Gemini + gemini-embedding-001"]
        GCS[("GCS<br/>data, artifacts, models")]
        REG["Vertex AI<br/>Model Registry"]
        LOG["Cloud Logging<br/>+ Monitoring"]
    end
    API -->|function calling + RAG| GEM
    SUR -->|load model at start| GCS
    REG --> GCS
    API --> LOG
```

| Layer | Friend's diagram | This proposal (course source) |
|---|---|---|
| Web UI | Next.js / React / Streamlit / Gradio | `frontend-react` (Next.js, `DataService.js`) — *cheese-app-v2* |
| Backend | FastAPI, Docker, Kubernetes | `api-service` FastAPI routers — *cheese-app-v2*; K8s via Pulumi — *cheese-app-v3* |
| Run orchestrator / result processor | Boxes | Orchestrator state machine (§6.3) + verifiers inside `api-service` |
| LLM & agent | OpenAI / Anthropic / Llama + LangChain / LlamaIndex | Gemini on Vertex AI, function-calling agent — *llm-rag* "Agents" |
| Vector store | pgvector / Pinecone | ChromaDB — *llm-rag*, *cheese-app-v2* `vector-db` |
| Files & artifacts | S3 / MinIO | GCS |
| Experiment tracking | MLflow / W&B | W&B — *model-training* |
| Cache / queue | Redis / RabbitMQ | Postgres job table + worker Deployments/Jobs |
| Training & retraining | (none) | Vertex AI custom jobs + Vertex AI Pipelines + Model Registry — *model-training*, *ml-workflow* |
| Deployment | (none) | Pulumi `deploy_images` → Artifact Registry → `deploy_k8s` GKE — *cheese-app-v3* |
| CI/CD | (none) | pre-commit + pytest + GitHub Actions — *cheese-app-ci-cd* |

### 6.3 Agent / orchestrator state machine

Deterministic step order; the LLM is used in three bounded steps (`SPECIFY`, `EXPLAIN`, and intent parsing). The LLM chooses *which retrieval or facts tool to call* (as in the course's Cheese Expert Agent) but never picks the numeric value of the next experiment.

```mermaid
stateDiagram-v2
    [*] --> SPECIFY
    SPECIFY --> VALIDATE: LLM proposes typed space or workload spec with citations
    VALIDATE --> SPECIFY: verifier rejects, retry once
    VALIDATE --> SUGGEST: verified, or wide default if evidence is missing
    SUGGEST --> RUN: surrogate proposes next config or load level
    SUGGEST --> RUN: uncertainty high, fall back to TPE or bisection
    RUN --> RUN: timeout or failure, retry once then record as failed
    RUN --> UPDATE: trial result written to postgres
    UPDATE --> EXPLAIN
    EXPLAIN --> DECIDE: rationale checked against the trial log
    DECIDE --> SUGGEST: budget left and not converged
    DECIDE --> REPORT: budget spent or converged
    REPORT --> [*]
```

### 6.4 Deployment topology on GKE (course `deploy_k8s` pattern)

```mermaid
graph LR
    B[Browser] -->|"nginx-ip.sslip.io"| LB[LoadBalancer Service]
    LB --> I[Nginx Ingress Controller]
    I -->|"/ path"| F["frontend Service :3000"]
    I -->|"/api-service path"| A["api-service :9000 (HPA)"]
    A --> S["surrogate-service ClusterIP"]
    A --> V["vector-db Service :8000"]
    A --> P[("postgres StatefulSet")]
    V -.->|one-time load| J["vector-db-loader Job"]
    W1["runner-ml Deployment"] --> P
    W2["runner-sys Deployment (HPA)"] --> P
    W2 -->|open-loop load| T["sample-targets Service<br/>separate namespace"]
```

### 6.5 Data flow (MS4 diagram: ingestion → preprocessing → model/inference → API → frontend)

```mermaid
flowchart LR
    subgraph OFFLINE["Offline: ingestion to trained model"]
        A1["HPO-B JSON<br/>+ surrogates"] --> P1["data-processor<br/>clean, split, DVC snapshot"]
        A2["Alibaba MSRTMCR<br/>subset by day and hour"] --> P1
        P1 --> G[("GCS: parquet + DVC")]
        G --> T1["model-training<br/>Vertex AI custom jobs + W&B"]
        T1 --> E1["evaluate on meta-validation<br/>gate vs incumbent"]
        E1 --> R1["Vertex AI Model Registry"]
    end
    subgraph ONLINE["Online: inference to interface"]
        D1["User docs, code, links"] --> V1["chunk, embed, load<br/>ChromaDB"]
        R1 --> S1["surrogate-service"]
        V1 --> API1["api-service<br/>orchestrator"]
        S1 --> API1
        API1 --> RN["runners<br/>ml or sys"]
        RN --> DB1[("postgres trials")]
        DB1 --> API1
        API1 --> UI["frontend-react<br/>chat, run view, compare"]
    end
```

### 6.6 Sequence: ML experiment

```mermaid
sequenceDiagram
    actor U as User
    participant FE as frontend-react
    participant API as api-service
    participant VDB as vector-db
    participant LLM as Gemini on Vertex AI
    participant SUR as surrogate-service
    participant RUN as runner-ml
    participant DB as postgres

    U->>FE: Upload docs, pick task and trial budget
    FE->>API: POST documents and experiments
    API->>VDB: chunk, embed, load
    API->>LLM: SPECIFY with retrieved chunks (function calling)
    LLM-->>API: typed search space with chunk citations
    API->>API: verify schema and citations, retry once on reject
    loop until budget spent or converged
        API->>SUR: suggest(space, history)
        SUR-->>API: candidates with mean, std, gate decision
        API->>DB: enqueue trial
        RUN->>DB: claim trial
        RUN-->>DB: write metrics or failure
        API->>DB: read result and update history
        API->>LLM: EXPLAIN using trial-log tools
        LLM-->>API: rationale text
        API->>API: verify every number appears in the trial log
        API-->>FE: stream trial, rationale, best-so-far
    end
    API-->>FE: final report with comparison vs random search and TPE
```

### 6.7 Sequence: systems experiment (with safety checks)

```mermaid
sequenceDiagram
    actor U as User
    participant FE as frontend-react
    participant API as api-service
    participant LLM as Gemini on Vertex AI
    participant SUR as surrogate-service
    participant RUN as runner-sys (k6)
    participant T as Target service

    U->>FE: Register target, upload OpenAPI or README, set SLO
    FE->>API: POST targets and documents
    API->>T: GET /.well-known/nextrun.txt (ownership check)
    T-->>API: token matches, otherwise request rejected and no load is sent
    API->>LLM: SPECIFY workload from docs (endpoint mix, payload, SLO)
    LLM-->>API: workload spec with citations
    API->>API: verify spec and apply caps (max rps, duration, daily minutes)
    loop until budget spent or knee located
        API->>SUR: next load level given observed points
        SUR-->>API: proposed rps with predicted curve and uncertainty
        API->>RUN: run open-loop step at proposed rps
        RUN->>T: constant-arrival-rate load
        T-->>RUN: responses
        RUN-->>API: p50, p95, p99, errors, throughput, CPU, memory
    end
    API->>LLM: EXPLAIN bottleneck from measured metrics (tools return facts)
    LLM-->>API: report with metric citations
    API-->>FE: capacity estimate, curve, bottleneck analysis
```

### 6.8 Training and retraining pipeline (course `ml-workflow` pattern, with a gate)

```mermaid
flowchart LR
    TRG{{"Trigger: schedule, new-trials threshold, or push to main"}} --> C["data-collector"]
    C --> PR["data-processor<br/>DVC snapshot ID"]
    PR --> TR["model-training<br/>candidates + W&B"]
    TR --> EV["model-evaluation<br/>meta-val regret or knee error"]
    EV --> Q{"beats incumbent by threshold?"}
    Q -->|yes| DP["model-deploy<br/>Registry then surrogate-service rollout"]
    Q -->|no| KP["keep incumbent and log the rejection"]
```

### 6.9 CI/CD (course `cheese-app-ci-cd` pattern extended to deployment)

```mermaid
flowchart LR
    PC["pre-commit<br/>black, flake8, yaml"] --> PR["Pull request"]
    PR --> B["build<br/>Buildx, tag github.sha"]
    B --> L["lint-and-format"]
    B --> U["unit-tests"]
    B --> I["integration-tests<br/>FastAPI TestClient, recorded LLM fixtures"]
    B --> S["system-tests<br/>docker compose up, real HTTP"]
    L --> SUM["test-summary<br/>coverage gate: 50 percent MS4, 70 percent MS5"]
    U --> SUM
    I --> SUM
    S --> SUM
    SUM --> M{"merge to main"}
    M -->|yes| IMG["Pulumi deploy_images<br/>push to Artifact Registry"]
    IMG --> K8S["Pulumi deploy_k8s<br/>GKE rollout"]
    K8S --> SM["smoke test<br/>health, docs, one sample experiment"]
```

### 6.10 Data model

```mermaid
erDiagram
    WORKSPACE ||--o{ DOCUMENT : has
    WORKSPACE ||--o{ EXPERIMENT : owns
    WORKSPACE ||--o{ TARGET : registers
    EXPERIMENT ||--o{ TRIAL : contains
    EXPERIMENT ||--o| SPACE : defined_by
    TRIAL ||--o| RECOMMENDATION : chosen_via
    MODEL_VERSION ||--o{ RECOMMENDATION : produced

    WORKSPACE {
        uuid id PK
        string token_hash
    }
    DOCUMENT {
        uuid id PK
        string kind "pdf md code url"
        string uri
        string status
    }
    TARGET {
        uuid id PK
        string base_url
        timestamp verified_at
        json caps
    }
    EXPERIMENT {
        uuid id PK
        string kind "ML or SYS"
        string goal
        int budget
        string status
    }
    SPACE {
        uuid id PK
        json spec
        json evidence_ids
        string verifier_result
    }
    TRIAL {
        uuid id PK
        int idx
        json config
        json metrics
        string source "surrogate fallback user"
        string status
    }
    RECOMMENDATION {
        uuid id PK
        float mean
        float std
        string gate_decision
        text rationale
    }
    MODEL_VERSION {
        uuid id PK
        string kind "ml or sys"
        string gcs_uri
        string wandb_run
        timestamp promoted_at
    }
```

---

## 7. Milestones, work split for five people, and gates

### 7.1 What the course requires and what we deliver

| Milestone (due) | Course requirement (from the milestone pages) | Our deliverable | Evidence for the TF |
|---|---|---|---|
| **MS1** (09/29, PDF, 1–2 pages, ≤3 OK) | SOW; mandatory *Data Sources* and *Scope & Preliminary Design*; 2–3 minimum-complexity components; wireframes; risks; week-level milestones | Appendix A | Submitted PDF |
| **MS2** (10/20) | Containerized components; `docker compose up` end to end; dataset versioning (DVC or similar); `uv` + `pyproject.toml`; LLM teams: RAG with chunking + vector DB + one complete retrieval flow; other-modality teams: train or adapt a baseline model; app skeleton or clickable mock-up; logs + sample input→output | `data-pipeline` containers for HPO-B and Alibaba → DVC → GCS; ChromaDB + `vector-db-cli` retrieval flow on both corpora; **also** a baseline surrogate trained for each track (we span both team types); `sample-targets` + k6 runner prototype; API skeleton + Postgres; Figma mock-up | Compose brings everything up; retrieval log; baseline W&B runs; sample input→output artifacts |
| **MS3** (11/12) | W&B; serverless training on Vertex AI with ≥1 logged, reproducible run; Cloud Run/Functions deployment; ≥1 automated pipeline (Vertex AI Pipelines or equivalent); basic monitoring; working API exposing model predictions with docs + tests | Vertex custom jobs for candidate surrogates (both tracks); Vertex Pipeline: collect → process → train → evaluate; `api-service` + `surrogate-service` on Cloud Run; Cloud Logging; OpenAPI docs + tests; guardrails + verifier v1; first regret and knee-error curves | W&B screenshots; deployed URL answering `/suggest`; pipeline run record; log dashboard |
| **MS4** (12/01) | Containerized frontend; chat-style UI with citations for LLM teams; responsive layout, loading indicators, error/empty states; CI on every commit/PR; unit + integration + system tests; ≥50% API/backend coverage; architecture docs (mockups, architecture, data-flow, sequence diagrams); one-command local run | Full UI (chat with citations, ML run view, systems run view, compare tab); GitHub Actions per §6.9; all diagrams in this document (already drafted); recorded LLM fixtures so CI needs no API key | Green CI; coverage report; single-command demo |
| **MS5** (12/11; showcase 12/10) | Kubernetes deployment + manual scaling demo; Actions unit tests per container, integration tests on every PR, auto-deploy on merge; ≥70% API/backend coverage; automated retraining on new data/code; validation gates deployment; 6-min video; 600–800-word blog; public URL + QR code at the showcase | GKE via Pulumi; CD on merge; retrain pipeline with promotion gate for **both** models; scale-up/down demo with load generators as workers; booth demo where classmates race the advisor against baselines from their own devices | Live public URL; recorded scaling; pipeline run showing one rejected and one accepted model |

**Timeline warning:** MS4 (12/01) to MS5 (12/11) is ten days, with the showcase on 12/10. GitHub Actions and the Pulumi/GKE work must start during MS3–MS4.

### 7.2 Ownership: five tracks, all substantial

| # | Track (owner) | Owns | Buddy for cross-review | Peak load |
|---|---|---|---|---|
| **P1** | ML modeling | HPO-B pipeline; ML surrogate family and training; ML eval harness; ablations vs LLAMBO; retrain gate for `ml-surrogate` | P2 | MS2–MS3, MS5 |
| **P2** | Systems modeling and runner | Alibaba pipeline; sys-curve model; `sample-targets`; `runner-sys` (k6, open-loop) with guardrails; systems eval harness; retrain gate for `sys-curve` | P1 | MS2–MS4 |
| **P3** | LLM, RAG, agent | `vector-db` + `vector-db-cli`; chunking comparison; Gemini function-calling agent; verifiers; recorded fixtures; LLM evaluations | P4 | MS2–MS4 |
| **P4** | Backend and platform | `api-service` routers; orchestrator state machine; Postgres + job queue; `surrogate-service`; Cloud Run deploy; logging/monitoring; API tests | P3 | MS2–MS4, MS5 |
| **P5** | Frontend and DevOps | `frontend-react`; Figma; pre-commit; GitHub Actions; Pulumi `deploy_images`/`deploy_k8s`; GCP setup and budget alerts; showcase, video, blog | P4 | MS4–MS5 |

Rebalancing: P3 finishes the heaviest RAG work by MS3 and then builds the chat and citations UI with P5; P1 and P2 move to evaluation, retraining and documentation after MS3. **Every PR is reviewed by the buddy**, and each week one person demos another person's component — the course requires every member to answer on every part.

### 7.3 Work by milestone

| Track | MS2 (by 10/20) | MS3 (by 11/12) | MS4 (by 12/01) | MS5 (by 12/11) |
|---|---|---|---|---|
| **P1 ML** | `data-pipeline/hpob` container → parquet → DVC → GCS; pooled-regressor baseline; L0/L1 curves on 3 test tasks (W&B) | Vertex jobs for 3 surrogate families; pick winner on meta-val; pipeline components; eval harness v1 | Package into `surrogate-service`; ablations A/B incl. LLAMBO; unit tests | Retrain trigger + promotion gate; final ML tables; scale test of `/suggest` |
| **P2 Sys** | `data-pipeline/alibaba` (2–6 h of MSRTMCR → task windows → DVC); `sample-targets` v1; k6 open-loop prototype; S0/S1 baselines | Train curve models on Vertex + W&B with S2/S3 baselines; guardrails (ownership token, caps, kill switch) + tests; dense-sweep ground truth on targets | `runner-sys` as queue worker; systems eval harness; bottleneck ground-truth tests; system tests in CI | Retrain trigger + gate; GKE load-generator scaling; cost caps; final systems tables; demo script |
| **P3 LLM** | `vector-db` container; chunk → embed (`gemini-embedding-001`) → load; recursive vs semantic chunking compared; retrieval flow documented for both corpora | Function-calling agent (`SPECIFY`, `EXPLAIN`); verifier v1 (schema, citations, numeric claims); recorded fixtures; LLM eval sets | Streaming chat + citations contract; verifier v2 (injection tests, abstention); token-cost tracking | Final LLM evaluation and abstention report; help with UI polish and video |
| **P4 Backend** | `api-service` skeleton + Postgres schema + OpenAPI v0; compose one-command | Orchestrator (stubs → real); job queue; Cloud Run deploy of API + surrogate service; Cloud Logging; API docs; unit/integration tests | Full API contract; workspace tokens; rate limiting; ≥50% coverage; ER and sequence diagrams verified | HPA behavior; migrations; ≥70% coverage; alerts; failure-recovery tests (timeout, LLM error) |
| **P5 FE/DevOps** | GCP project, service accounts, buckets, budget alerts, **GPU quota request on day 1**; Figma mock-up; Next.js skeleton; pre-commit; repo skeleton | Pulumi `deploy_images`; CI v1 (build, lint, unit); UI pages on mock data | Full UI with loading/error/empty states; full CI (§6.9); docs assembled | Pulumi `deploy_k8s`; CD on merge; scaling demo; showcase URL + QR; video and blog |

### 7.4 Decision gates (the honesty mechanism)
- **G1 (~10/13):** ML pooled regressor beats random search at ≤20 trials on ≥ half of meta-val tasks; k6 open-loop runner works and S0/S1 run end-to-end on a sample target. If not, fix the pipeline before building on it.
- **G2-ml (~11/05):** best meta-learned surrogate beats TPE and GP-BO at ≤20 trials on average rank. If not, keep the simpler system and reposition on the specification/verification design.
- **G2-sys (~11/05):** pretrained curve model beats S2/S3 at ≤6 runs on **real sample-target load tests**. If not, drop the pretraining claim and ship S2/S3 (still a working product).
- **G3 (~11/20):** stretch go/no-go — ML Real Mode, combined accuracy-vs-latency view, URL ingestion.

### 7.5 Staff evaluability
The course requires that staff can run every major component without private systems: public deployment, one-command local run, sample targets and HPO-B oracles that need no GPU, and recorded LLM fixtures for tests. Document how staff can supply their own Vertex credentials or use the hosted instance.

---

## 8. Explain how it works and test results (guideline §4)

### 8.1 Built by us vs. used from elsewhere

| Trained/built by us | Used off the shelf |
|---|---|
| Two meta-learned surrogates and their training/eval/gating pipeline | HPO-B data and surrogate oracles; Alibaba traces |
| Orchestrator, verifiers, guardrails, runners, sample targets | Gemini and `gemini-embedding-001` (no fine-tuning) |
| RAG ingestion and retrieval flow; evaluation harnesses | ChromaDB, Postgres, FastAPI, Next.js, W&B, k6, Optuna, LLAMBO (as baseline) |

### 8.2 Input → output traces (templates — replace with real run logs at MS2/MS3)
- **ML:** `docs/<algorithm-guide>.pdf` → chunk count → typed search space with `evidence: <chunk id>` per field → verifier result → surrogate candidates (mean, std, gate decision) → trial metrics → rationale → numeric-claim check → best-so-far vs. random and TPE.
- **Systems:** target registration → ownership check result → workload spec with citations → caps applied → per-step load level, p50/p95/p99, error rate → predicted curve and uncertainty → estimated SLO-limited capacity → bottleneck explanation with metric citations.

*Showing the trace does not show the answer is correct; §8.3 does.*

### 8.3 What success means and how we test it
Thresholds are fixed at G1/G2, not invented now.

**ML**
- **H1:** L3 has lower normalized regret and better average rank than L0/L1/L2 at 5, 10, 20, 50 trials on HPO-B-v3 meta-test tasks (5 fixed seeds, paired test).
- **H2:** L3/L4 beat Ablation A (LLM-only proposals) and Ablation B; report LLM cost per trial.
- **H3:** on spaces whose parameter semantics we can recover, RAG-grounded ranges cover more of each task's top-decile configurations than no-RAG ranges at comparable volume (HPO-B's own evaluated configs are the ground truth).

**Systems**
- **H-S1:** S4 locates the SLO-limited capacity with lower error at fixed run budgets (4, 6, 8) and fewer runs to ±10% than S0–S3 — on **(a)** held-out Alibaba services (simulated runs from held-out curves) and **(b)** sample targets with dense-sweep ground truth from real load tests.
- **H-S2:** LLM-proposed workload specs (endpoint mix, payload, SLO) agree with the target owner's reference spec on sample targets (coverage, SLO match).
- **H-S3:** bottleneck explanations name the injected bottleneck type (CPU, pool, downstream latency, none) correctly, and every quoted number matches the measured metrics.

**Shared**
- **H4:** fraction of numeric claims in explanations traceable to the log; small human rating with the sample size stated.
- **H5:** p95 latency of `/suggest` and the next-load-level endpoint; behavior under manual scale-up/down on GKE; cost per session.
- **Safety tests (CI):** unverified targets rejected; caps enforced; kill switch stops a run.

### 8.4 Difficult cases to test and report
Unseen search spaces (out-of-distribution → fallback); tiny budgets (3 trials); noisy latency (GC pauses, warm-up — discard the first seconds); coordinated omission (avoid by using open-loop arrival); non-monotone curves; targets that autoscale during a test; rate-limiting (429s treated as failures — throughput measured while errors climb is not a valid comparison); contradictory or missing documentation (the LLM must abstain); prompt-injection text in uploads; trial timeouts.

### 8.5 Known limitations
- ML "runs" use HPO-B surrogate oracles (XGBoost fits to sparse data) unless Real Mode ships.
- Alibaba load is normalized and its RT statistic may be a mean, so the pretrained prior is a *shape prior*; "p95" predictions are approximate until validated on real targets.
- Sample targets are small, single-node services; conclusions about large distributed systems are out of scope.
- HPO-B space names may be unrecoverable for some spaces (H3 subset).
- Live retraining data is tiny; the pipeline mechanics are the deliverable, not a claim of continual improvement from classmates' trials.

---

## 9. Negative-pattern checklist (guideline §5)

| Pattern | Assessment |
|---|---|
| Trivial application | No — two meta-learned models, verified LLM roles, evaluation against published baselines |
| Generic chatbot wrapper | Low risk — the LLM never picks the numbers; without the trained surrogates there is no recommendation engine |
| Vague/unclear problem | Addressed — one user persona, two named workloads, named competitors. Residual risk: the gap is a combination/evaluation gap (§2.4) |
| Overly ambitious scope | **Real risk (two workloads).** Managed: shared core, gates G1–G3, cut order in §10 |
| Lack of infrastructure depth | No — Docker/Compose, DVC, Vertex training + Pipelines + Registry, W&B, Cloud Run, Pulumi, GKE, CI/CD, monitoring |
| Over-reliance on AI suggestions | **Real risk** — I drafted this. The team must read the prior-art papers, choose the model families, and defend the LLM/model split independently |

---

## 10. Risks, cut order, and budget

**Top risks:** (1) scope; (2) Alibaba data-to-task validity (§5.3 item 2); (3) prior-art overlap; (4) GPU quota — the course README warns that quota approval "usually takes a few hours" and a new account "may not be approved," so both surrogates are designed to train on CPU; (5) LLM quota/cost; (6) MS4→MS5 crunch; (7) misuse of the load generator (guardrails tested in CI); (8) GKE cost if left running; (9) coordination across five people.

**Cut order if time runs short:** combined accuracy-vs-latency view → ML Real Mode → URL ingestion → DeepPerf/Jamshidi config-knob transfer → LCBench → Ablation B breadth → number of HPO-B spaces → deep-kernel GP / Transformer candidates (keep the simple ones). **Never cut:** baseline ladders, the verifier, the guardrails, the gated retrain pipeline, the sample-target validation.

**GCP budget — rough planning estimates only; recheck in the GCP pricing calculator; set alerts at $100 and $200:**

| Item | Estimate |
|---|---|
| Vertex AI training (two small surrogate families, CPU-first) | $15–40 |
| Cloud Run services (scale to zero) | $5–20 |
| Postgres (container on GKE/VM; Cloud SQL only if needed) | $10–40 |
| Gemini + embeddings (development + evaluation harness) | $20–60 |
| Load-test compute (dense sweeps on sample targets, evaluation runs) | $5–20 |
| GKE for MS5 only, ~10 days, torn down afterward | $40–80 |
| Storage, registry, logging | $5–10 |
| **Planning range** | **~$100–270; aim for ≤ $200** |

Biggest levers: GKE uptime, LLM-baseline evaluation volume, Postgres choice. Do not leave a Vertex endpoint deployed idle — serve models from `surrogate-service` (loads from GCS/Registry) instead of a standing endpoint, and undeploy any endpoint used only to capture MS3 evidence.

---

## 11. References
- Course pages: [projects](https://harvard-iacs.github.io/2026-AC215/projects/) · [MS1](https://harvard-iacs.github.io/2026-AC215/milestone1/) · [MS2](https://harvard-iacs.github.io/2026-AC215/milestone2/) · [MS3](https://harvard-iacs.github.io/2026-AC215/milestone3/) · [MS4](https://harvard-iacs.github.io/2026-AC215/milestone4/) · [MS5](https://harvard-iacs.github.io/2026-AC215/milestone5/)
- Course repos: [llm-rag](https://github.com/dlops-io/llm-rag) · [model-training](https://github.com/dlops-io/model-training) · [ml-workflow](https://github.com/dlops-io/ml-workflow) · [serverless-deployment](https://github.com/dlops-io/serverless-deployment) · [cheese-app-v2](https://github.com/dlops-io/cheese-app-v2) · [cheese-app-v3](https://github.com/dlops-io/cheese-app-v3) · [cheese-app-ci-cd](https://github.com/dlops-io/cheese-app-ci-cd)
- ML: [HPO-B](https://arxiv.org/abs/2106.06257) · [repo](https://github.com/machinelearningnuremberg/HPO-B) · [AgentHPO](https://arxiv.org/abs/2402.01881) · [MLCopilot via survey](https://arxiv.org/html/2411.10478v2) · [LLAMBO](https://hub.optuna.org/samplers/llambo/) · [LoRA Code Llama vs Optuna](https://arxiv.org/pdf/2504.06006) · [Tunability](https://arxiv.org/pdf/1802.09596)
- Systems: [Alibaba microservices traces](https://github.com/alibaba/clusterdata/tree/master/cluster-trace-microservices-v2022) · [LLM4Perf](https://arxiv.org/abs/2512.16070) · [Self-adaptive fuzzy RL perf testing](https://arxiv.org/pdf/1908.06900) · [RL-assisted load test generation](https://arxiv.org/pdf/2007.12094) · [Load testing for ML serving at scale](https://arxiv.org/pdf/2606.22013) · [DeepPerf](https://github.com/DeepPerf/DeepPerf) · [Jamshidi ASE'17](https://github.com/pooyanjamshidi/ase17)

---

## Appendix A — MS1 Statement of Work (paste-ready draft, target ≤ 3 pages)

**Title:** NextRun: An Agentic Platform That Chooses the Next Experiment — for Models and for Services
**Authors:** *[names, emails]*

**Background and motivation.** Experimentation is the core loop of ML application work, and every experiment costs compute and time. A typical team — including every team in this course — must choose a good model configuration and then show that the deployed API meets a latency target under load, on a fixed cloud budget. Today these are separate chores: experiment trackers such as ClearML, Aim and W&B log results, Optuna searches inside a search space the user must define by hand, and load-testing tools such as k6 and Locust run whatever load levels the user picks.

Recent research lets language models drive hyperparameter search (AgentHPO, MLCopilot, LLAMBO) and configuration sampling (LLM4Perf), and reinforcement learning has been used to find breaking points, but these methods put the LLM in charge of numeric decisions or need many runs per system. We want a cleaner split: models trained across thousands of prior experiments propose the next configuration or load level, while a language model reads the user's documentation to specify the experiment, explains each decision from measured data, and is checked against that data. [Add team members' backgrounds and readings.]

**Problem statement.** ML application teams on small cloud budgets need to choose model configurations and verify serving capacity with as few experiments as possible; we build and deploy an agentic platform whose trained models propose the next configuration or load level, with an LLM that grounds specifications in the user's documents and whose explanations are verified against logged measurements, and we evaluate it against classical and LLM-only baselines.

**Data sources.**
- *HPO-B (v3):* 16 search spaces, 101 datasets, ~6.35M hyperparameter evaluations from OpenML with meta-train/validation/test splits and fixed seeds (JSON; MIT-licensed repo; direct download verified). Suits the ML workload because it is exactly cross-task configuration-to-performance data. *Challenges/plan:* unnamed columns (recover names from the paper and OpenML metadata), differing metric scales (per-task normalization), sparse evaluations (benchmark protocol and provided surrogates).
- *Alibaba cluster-trace-microservices v2022:* runtime metrics for ~20K production microservices; the call-rate/response-time table gives (normalized load, response time) at 60-second resolution. Suits the systems workload as pretraining data for latency-versus-load curves. *Challenges/plan:* load values are normalized and the response-time statistic must be confirmed (learn curve shape in relative-load space; validate on controlled load tests of our own sample services); large volume (use 2–6 hours; DVC to GCS).
- *Documents:* public algorithm and web-framework documentation plus user uploads, for RAG grounding.
- *Ground truth for validation:* small containerized target services with injected, known bottlenecks, measured by dense load sweeps.

**Scope and preliminary design.** *Objectives:* (1) an ML surrogate that beats random search and Optuna TPE at small trial budgets on held-out tasks; (2) a curve model that locates SLO-limited capacity with fewer load-test runs than fixed ramps, bisection and untrained regression; (3) citation-verified LLM specifications and explanations; (4) a deployed multi-user web app with a dashboard; (5) automated, gated retraining. *Boundaries:* ML configuration experiments and HTTP service load experiments only; no execution of user code; load only against sandbox targets or verified, user-owned endpoints with hard caps. *Models we will understand and explain:* gradient-boosted trees, deep ensembles, Gaussian-process surrogates and acquisition functions, neural-process-style curve completion, queueing-shaped latency curves, embedding-based retrieval, schema-constrained function calling. *Design:* React/Next.js UI; FastAPI API with an orchestrator state machine; ChromaDB RAG; Gemini on Vertex AI; Postgres trial store; surrogate service; runner workers; Vertex AI training and Pipelines with W&B; Pulumi and GitHub Actions to GKE (wireframes in Appendix B). *Complexity components:* heterogeneous data, scalability, models challenging to train. *Fun factor:* a live race where classmates pit the advisor against baselines from their own devices. *Limitations and risks:* prior-art overlap; normalized load data; benchmark-oracle evaluation on the ML side; two workloads in one semester; tight MS4→MS5 window. *References:* §11.

**Milestones (tentative):** 09/29 SOW · Oct wk 1–3 data pipelines, RAG, baselines, sample targets → 10/20 MS2 · Oct 21–Nov 11 Vertex training, API on Cloud Run, guardrails, first evaluation → 11/12 MS3 · Nov 13–30 full UI, CI, tests, docs → 12/01 MS4 · Dec 2–10 GKE, gated retraining, video/blog, showcase 12/10 → 12/11 MS5.

---

## Appendix B — Wireframes (ASCII; redraw in Figma for MS2)

```
[1] Workspace and Specify
┌────────────────────────────────────────────────────────────┐
│ NextRun ▸ Workspace: <name>     [ML experiment] [Systems]  │
├───────────────┬────────────────────────────────────────────┤
│ Documents     │ Chat                                       │
│  • guide.pdf  │  You: tune this model for the dataset      │
│  • openapi.json│ Advisor: proposed space                   │
│  [Upload]     │   C: 1e-3..1e3 (log)  [cite: guide p4]     │
│               │   gamma: ...          [cite: paper s3]     │
│ Task / Target │  [Approve] [Edit] [Use wide default]       │
│  [dataset v]  │                                            │
└───────────────┴────────────────────────────────────────────┘

[2] ML run view
┌────────────────────────────────────────────────────────────┐
│ Trial 7/20   best so far: <metric>          [Pause] [Stop] │
│ # | config | result | source (surrogate / TPE fallback)     │
│ Why this next? "<rationale citing trials 3 and 5>"         │
│ chart: best-so-far vs trial                                │
└────────────────────────────────────────────────────────────┘

[3] Systems run view
┌────────────────────────────────────────────────────────────┐
│ Target: <url>  verified ✓   SLO: p95 <= 300 ms             │
│ Run 4/8   offered load: <rps>   p95: <ms>   errors: <%>    │
│ chart: latency vs load (observed points, predicted curve   │
│        with uncertainty band, SLO line, estimated knee)    │
│ Bottleneck: "<explanation citing measured CPU and p95>"    │
│ Caps: max rps / run length / daily minutes         [KILL]  │
└────────────────────────────────────────────────────────────┘

[4] Compare
┌────────────────────────────────────────────────────────────┐
│ ours ─── random ─ ─ TPE ····  (or fixed ramp / bisection)  │
│ table: budget 5/10/20 -> regret (ML) or knee error (Sys)   │
└────────────────────────────────────────────────────────────┘
```
Required at MS4: loading indicators, error states ("verifier rejected 2 fields — using default range"), empty states ("no documents yet").

---

## Appendix C — Week-1 checklist

1. **Everyone** reads AgentHPO, MLCopilot, LLAMBO, LLM4Perf and one RL-based adaptive-testing paper; write two sentences each on what it does *not* do. Re-scope if any already does the §2.4 split.
2. **P5:** create the GCP project; service accounts as in the course (`deployment`, `gcp-service`, plus training and pipeline accounts); GCS buckets; W&B key; budget alerts at $100/$200; **request T4 GPU quota now** (may take hours or be denied — plan CPU).
3. **P1:** download HPO-B; list the 16 search spaces, algorithms, parameter names and bounds; mark which are recoverable.
4. **P2:** read the Alibaba trace README for the definition of the RT statistic and the normalization; download one hour of MSRTMCR with `fetchData.sh`; inspect the columns; check the terms of use. Inspect DeepPerf's `Data` folder and CSV layout (undocumented on its README).
5. **P2:** confirm k6's constant-arrival-rate (open-loop) executor in a container against a toy FastAPI service.
6. **P3:** run the course `llm-rag` tutorial end to end (chunk → embed → load → query → agent) as the template for `vector-db`.
7. **P4:** clone `cheese-app-v2` and `cheese-app-ci-cd` and stand up the compose layout, one test at each level (unit, integration, system).
8. **P1/P2:** run random search and TPE (ML) and fixed-ramp and bisection (systems) on 2–3 tasks or targets; save the curves as the first evidence artifact.
9. **Team:** each member restates the architecture and the LLM/model split in their own words.
