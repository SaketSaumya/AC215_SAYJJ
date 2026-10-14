# Agents, Tools and Retrieval

The four reasoning agents (Request Understanding, Experiment Planning, Provisioning, Result Analysis), the shared tool layer and optional RAG. All of them run in the **`agents-service`** container ([code-structure.md](code-structure.md)). The coordinator calls each agent through an internal HTTP route ([api.md](api.md#internal-service-apis-draft)). Only this container holds Gemini/Vertex AI credentials; it has no Kubernetes credentials and no database write access. Agent designs follow the team's design document. The framework is Google ADK with Gemini on Vertex AI ([D3](decisions.md#d3-google-adk-for-agents), [D4](decisions.md#d4-gemini-on-vertex-ai)). The course reference is `dlops-io/llm-agent-google-adk` (Lecture 6).

## 1. Principles

1. **Agents reason; the Harness decides.** Agents handle semantic understanding, reasoning and planning. The Harness handles deterministic validation, authorization and execution. No agent output is used without a Pydantic check and a Harness check.
2. **Typed in, typed out.** One input contract, one output contract per agent ([contracts.md](contracts.md)).
3. **No agent-to-agent calls.** The Coordinator invokes every agent and passes information between them. For example, analysis feedback reaches the planner through `Campaign.campaign_history`.
4. **Read-only, restricted tools.** Agents may retrieve and compute but never change state: no deploying, no load, no writes. Privileged operations go through the Coordinator and the Harness. Every tool is limited to the current campaign.
5. **Budgeted and bounded.** Every model call reserves tokens first and has a timeout. Loops have fixed limits: 3 understanding rounds, 2 planning revisions.
6. **Engineered context.** Agents receive compact summaries and fetch details through tools. The Analysis Agent retrieves history itself instead of receiving it all.

## 2. Agent package layout

```
src/agents-service/atlas_agents/
├── api/                    # internal FastAPI routes, one per agent (integration owner TBD)
├── runtime/                # ADK/Gemini configuration, token-budget callbacks, FakeLlm
├── tools/                  # read-only tools
├── rag/                    # optional (Akul)
└── <agent>/                # request_understanding/, planning/, provisioning/, analysis/
    ├── agent.py            # ADK agent definitions
    ├── service.py          # implements the agent's interface (contracts.md section 13) with the runtime
    ├── stub.py             # deterministic placeholder, selectable per agent
    ├── tools.py            # which shared tools this agent may use
    └── prompts/*.md
```

The shared runtime (`atlas_agents/runtime/`) handles the ADK plumbing. It creates a fresh `Runner` with an in-memory session per call, puts `campaign_id` into the session state for tool scoping, validates the output against the contract (one re-ask on failure), and applies the token-budget callbacks.

**Translating the team's pseudocode.** The planning pseudocode is written in the style of the OpenAI Agents SDK (`Agent(name, instructions, tools, output_type)`, `Runner.run(...)`, `final_output_as(...)`). ADK has direct equivalents, so the design is unchanged ([open issue 2](open-issues.md#2-agent-framework-adk-vs-openai-agents-sdk)):

| Team pseudocode (Agents SDK style) | ADK |
|---|---|
| `Agent(name=…, instructions=PROMPT, tools=[…], output_type=Model)` | `LlmAgent(name=…, instruction=PROMPT, tools=[…], output_schema=Model, model=…)` |
| `await Runner.run(agent, input)` | `runtime.run(agent, payload)`, which wraps `Runner.run_async(...)` |
| `response.final_output_as(Model)` | `Model.model_validate_json(final_response_text)` inside `runtime.run` |

## 3. Model configuration

| Setting | Value |
|---|---|
| Backend | Vertex AI (`GOOGLE_GENAI_USE_VERTEXAI=TRUE`, project, location, service account) |
| Model | `GEMINI_MODEL` (default `gemini-3.1-flash-lite`, as in the course), overridable per agent |
| Structured output | `output_schema`. Combining it with tools needs Gemini 3.x; otherwise a final formatting step |
| Temperature | 0.1 for Request Understanding and Provisioning (extraction and generation), 0.4 for the planner, 0.2 for the critic and analysis |
| Timeouts | Each model call ≤ 30 s; each agent invocation ≤ 45 s (the planning loop gets 90 s: up to 5 calls) |

**Token budget.** The Coordinator reserves a token allowance before each agent call and sends it with the request (`X-Token-Allowance`). Inside `agents-service`, ADK `before_model_callback` checks each model call against the remaining allowance (estimated input plus the output cap) and refuses the call if it would exceed it. `after_model_callback` adds the actual usage to a per-request tally. Every agent response returns that tally as `AgentCallRecord`s; the Coordinator writes them to `agent_calls` and commits the tokens used. `agents-service` never writes to the database.

## 4. The four agents

### Request Understanding Agent (Jiaqing / Remi)

Turns natural-language intent and partial JSON into a complete `CampaignSpec`. It only extracts what the user said: it never invents values, validates or authorizes.

```text
Coordinator sends CampaignRequest (round n, intent, spec, draft loaded by the Coordinator)
    ↓
LLM extracts values; precedence: this round's JSON > this round's text > draft
    ↓
Required field still missing?
    ├── yes, round < 3 → INCOMPLETE (questions + updated draft; the Coordinator saves the draft)
    ├── yes, round ≥ 3 → UNSUPPORTED ("please resubmit a complete request")
    ├── target type outside the current scope (REPOSITORY) → UNSUPPORTED
    └── no → apply documented defaults to optional fields (listed in defaults_applied) → RESOLVED
```

Tools: `retrieve_knowledge` (README and API specs, to find endpoints and payloads the user named), `inspect_image_metadata` (exposed ports), `list_targets`. The draft is loaded and saved by the Coordinator (plain code), so the agent stays stateless.

### Experiment Planning Agent (Lareina / Jiayu)

Designs the workload and the experiment: one `ExperimentSpec` per round. It runs in parallel with provisioning (branch A), so the service configuration of the current round is already fixed: the planner sees it as `campaign_state.current_service`. It may request a different configuration for later rounds with `service_change`. Internal planner → critic → reviser loop from the team design:

```python
# ADK form of the team design (shape, not final code)
planner = LlmAgent(name="ExperimentPlanner", instruction=PLANNING_PROMPT,
                   tools=planning_tools, output_schema=PlanningDecision, model=…)
critic  = LlmAgent(name="ExperimentPlanningCritic", instruction=CRITIC_PROMPT,
                   tools=critic_tools, output_schema=Critique, model=…)
reviser = LlmAgent(name="ExperimentPlanningReviser", instruction=REVISION_PROMPT,
                   tools=planning_tools, output_schema=PlanningDecision, model=…)

async def plan(context: PlanningContext) -> PlanningResult:
    planning_input = build_planning_input(context)
    decision = await runtime.run(planner, planning_input, PlanningDecision)
    for revision in range(MAX_REVISIONS + 1):           # bounded (team pseudocode looped forever)
        critique = await runtime.run(critic, (planning_input, decision), Critique)
        if critique.verdict == "PASS":
            return build_planning_result(decision)          # PROPOSE or STOP
        if critique.verdict == "REJECT":
            return PlanningFailedResult(reason="REVIEW_REJECTED", critique=critique)
        if revision == MAX_REVISIONS:
            return PlanningFailedResult(reason="REVISION_LIMIT_REACHED", critique=critique)
        decision = await runtime.run(reviser, (planning_input, decision, critique), PlanningDecision)
```

| Tool set | Tools |
|---|---|
| `planning_tools` | `retrieve_knowledge`, `check_policy` (dry run of the Policy Validator, no reservation), `query_experiment_evidence`, `get_optimization_strategy` |
| `critic_tools` | `retrieve_knowledge`, `query_experiment_evidence` |

Rules:
- Never change a service setting the user specified; `service_change` applies only to unset fields and only from the next round.
- Stay within the approved limits.
- Use the analysis feedback stored in the campaign history, and the reasons for any policy rejection.
- `STOP` is advisory; the Coordinator's Stop Evaluator makes the final decision.

### Provisioning Agent (Akul)

Generates Kubernetes `Deployment` and `Service` YAML for the approved image and the campaign's current service configuration, in parallel with planning (branch B). Workflow, checks and failure handling are in [execution.md §2](execution.md#2-provisioning-branch-b-steps-7-to-8). Tools: `inspect_image_metadata` (read-only registry lookup). Its output is always re-checked by manifest validation (owner TBD) before anything is applied.

### Result Analysis Agent (Yuanke)

Interprets processed evidence and gives findings and feedback for the next planning round. It does not run tests or decide SLO pass or fail. It retrieves previous experiments itself through the read-only `query_experiment_evidence` tool instead of receiving the full history.

```text
Coordinator provides AnalysisContext (campaign_id, campaign_spec, latest_evidence)
    → agent queries past experiments of this campaign (read-only)
    → compares valid evidence; identifies trends and possible bottlenecks
    → returns AnalysisResult (feedback: findings, hypotheses, recommendations;
      referenced_experiment_ids; uncertainties)
    → Coordinator stores the feedback on the experiment for the planner
```

Hypotheses are never treated as confirmed causes. Further tools (comparison, runbooks) are TBD in Yuanke's LLD; `retrieve_knowledge` and `compare_experiments` are available.

## 5. Shared tool layer (`atlas_agents/tools/`)

The team design names four tool groups. All tools are read-only and side-effect-free, and are registered as ADK `FunctionTool`s. They read `campaign_id` from the ADK tool context, never from model arguments.

| Group | Tool | Returns | Used by | Owner |
|---|---|---|---|---|
| Knowledge retrieval (optional) | `retrieve_knowledge(query, doc_types=None, k=5)` | Chunks with references, filtered to the campaign's target plus shared docs | all | Akul |
| Experiment evidence | `query_experiment_evidence(sql)` | Rows from campaign-scoped read-only views ([database.md §3](database.md#3-key-rules)) | planner, critic, analysis | Saumya |
| Computation | `get_optimization_strategy(...)` | Next load or configuration suggestion (bisection, grid, …) from current evidence | planner | Lareina (Jiayu) |
| Computation | `estimate(...)`, `compare_experiments(...)`, `detect_knee(...)` | Deterministic capacity bounds, comparisons, knee detection (`estimate` is also used by the Stop Evaluator) | analysis, Coordinator | Yuanke |
| Computation | `check_policy(experiment_spec)` | `PolicyDecision` dry run: no reservation, nothing saved | planner | Yuanke |
| Infrastructure (read-only) | `inspect_image_metadata(image)` | Exposed ports, entrypoint, size, from the registry API without pulling | request understanding, provisioning | Akul |
| Infrastructure (read-only) | `get_cluster_capacity()` | Free CPU and memory | planner | Saumya |
| MCP | optional | The same tools through an MCP server | | |

The team diagram lists "Cloud APIs, Terraform, Kubernetes" under infrastructure tools. Here these are read-only inspection tools only: agents cannot apply manifests or change cloud resources ([open issue 5](open-issues.md#5-infrastructure-tools-for-agents)).

## 6. Retrieval (RAG, optional)

Owner: Akul. **Optional for now** ([D13](decisions.md#d13-rag-optional-for-now)): off by default (`RAG_ENABLED=false`), and agents must work without it. When it is off, `retrieve_knowledge` is not registered and the ChromaDB container is not started. Code: `src/agents-service/atlas_agents/rag/`; ingestion command `docker-entrypoint.sh ingest <path>`; corpus in `corpus/`.

```mermaid
flowchart LR
    SRC["corpus/ files<br/>md, OpenAPI yaml/json"] --> CH["chunk"]
    CH --> EM["embed<br/>gemini-embedding-001"]
    EM --> DB[("ChromaDB<br/>atlas_knowledge")]
    SRC --> DOC[("documents table")]
    Q["retrieve_knowledge(query)"] --> EMQ["embed query"] --> DB
    DB --> R["top-k chunks + references"]
```

| Item | MS2 choice (refined in Akul's LLD) |
|---|---|
| Store | ChromaDB container with a persistent volume; collection `atlas_knowledge` |
| Embeddings | `gemini-embedding-001` on Vertex AI (as in the course's llm-rag) |
| Chunking | Markdown by heading, then about 1,000 characters with overlap; OpenAPI per operation |
| Metadata | `doc_id`, `target_id` (empty = shared), `doc_type`, `title`, `source_uri`, `chunk_index`, `content_hash` |
| Corpus | QuickPizza README and API description; k6 docs excerpts; team runbooks (saturation, knee, generator limits) |
| Safety | Retrieved text is data, not instructions; documents cannot grant permissions |

## 7. Testing agents

| Level | How |
|---|---|
| Unit (CI) | `FakeLlm` (an ADK `BaseLlm` subclass) returns scripted responses and tool calls, so prompts, tool wiring, loops and output validation are tested without Vertex AI |
| Golden cases | `tests/fixtures/agents/<agent>/*.json`, run live with `pytest -m live`, excluded from CI. Examples: a request becomes the expected spec; a critique returns `REVISE` on an over-limit proposal; generated manifests pass `check_manifests` |
| Evaluation (MS3+) | Repeated live runs over the golden cases, reporting correctness, tokens and latency |
