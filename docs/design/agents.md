# Agents, Tools and Retrieval

Conventions shared by the three reasoning agents of the [workflow](workflow.md) (steps 2, 4 and 8), the shared tool layer and RAG. Framework choice: Google ADK with Gemini on Vertex AI ([D3](decisions.md#d3-google-adk-for-agents), [D4](decisions.md#d4-gemini-on-vertex-ai)). The course reference is `dlops-io/llm-agent-google-adk` (Lecture 6).

## 1. Principles

1. **Agents reason; the harness decides.** An agent proposes; deterministic code validates, authorizes and executes. No agent output is trusted without a Pydantic check and a harness check.
2. **Typed in, typed out.** Each agent receives one input contract and returns one output contract ([contracts.md](contracts.md)).
3. **No direct agent-to-agent communication.** Agents never call each other and never submit experiments. The Coordinator invokes every agent and passes information between them through contracts. For example, the Analysis Agent's critic feedback reaches the planner through `PlanningContext`.
4. **Read-only, side-effect-free tools.** SQL, metrics, optimization, RAG and (optionally) MCP. Tools retrieve and compute but cannot change state, and every tool is limited to the current campaign.
5. **Budgeted.** Every model call reserves tokens first and records its real usage afterwards.
6. **Context is engineered.** Agents receive compact summaries (for example `EvidenceSummary`, not raw k6 output) and fetch details through tools when needed.

## 2. Anatomy of an agent package

```
agents/planning/
├── interface.py        # PlanningAgent Protocol (contracts.md section 4)
├── stub.py             # deterministic placeholder
├── agent.py            # ADK agent definition
├── service.py          # implements the interface using atlas.agents.runtime
├── tools.py            # which shared tools this agent may use, plus any private ones
└── prompts/
    └── planner.md
```

The shared runtime (`atlas/agents/runtime.py`, provided in the scaffolding) handles the ADK plumbing, so owners write only agent definitions, prompts and tools:

```python
# agents/planning/service.py (shape, not final code)
class GeminiPlanningAgent:
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime
        self.agent = build_planner(runtime.model_for("planning"), runtime.callbacks)

    async def plan(self, context: PlanningContext) -> PlanningResult:
        return await self.runtime.run(
            agent=self.agent,
            payload=context,               # serialized into the user message
            output_type=PlanningResult,    # validated with Pydantic; one re-ask on failure
            campaign_id=context.campaign_id,
            agent_name="planning",
        )
```

`AgentRuntime.run` does the following:

1. Creates a fresh ADK `Runner` with an `InMemorySessionService` for the invocation. The Coordinator owns all persistent state, so ADK sessions are never stored.
2. Puts `campaign_id` into the session state, which scopes the tools.
3. Sends the payload, collects the final response and validates it against `output_type`.
4. Raises `AgentOutputError` after one failed re-ask, or `BudgetBlocked` if the token budget refused a call.

## 3. Model configuration

| Setting | Value |
|---|---|
| Backend | Vertex AI: `GOOGLE_GENAI_USE_VERTEXAI=TRUE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, service account from `GOOGLE_APPLICATION_CREDENTIALS` |
| Model | `GEMINI_MODEL` (default `gemini-3.1-flash-lite`, as in the course), overridable per agent (`GEMINI_MODEL_PLANNING` and so on) |
| Structured output | `output_schema=<contract>` on the final agent. Combining it with tools needs a Gemini 3.x model. Otherwise the last sub-agent only formats the output |
| Generation | `temperature` 0.2 for Request Understanding and Analysis, 0.4 for the planner; `max_output_tokens` from the platform policy |
| Timeouts | Each model call ≤ 30 s; each agent invocation ≤ 45 s (shorter than the 60 s Coordinator lease) |

## 4. Token budget enforcement

Implemented once in `runtime.py` and attached to every agent as ADK callbacks:

```python
def before_model_callback(callback_context, llm_request) -> LlmResponse | None:
    estimate = estimate_input_tokens(llm_request) + policy.max_output_tokens_per_call
    if not budget_guard.try_reserve(campaign_id, BudgetResource.LLM_TOKENS, estimate):
        return blocked_response()          # skips the model call; runtime raises BudgetBlocked
    return None                            # proceed with the call

def after_model_callback(callback_context, llm_response) -> LlmResponse | None:
    usage = llm_response.usage_metadata
    budget_guard.settle(reservation, usage.prompt_token_count + usage.candidates_token_count)
    recorder.record(AgentCallRecord(...))  # agent_calls table
    return None
```

`budget_guard` and `recorder` are supplied by the Coordinator. This is the only path by which agent code touches the database, and it cannot raise a limit.

## 5. Agent designs (starting points for each LLD)

**Planner–critic loop.** In the decided workflow, the critic is the **Result Analysis Agent**, and the loop runs across rounds: the planner proposes, the experiment runs, the Analysis Agent critiques the plan in `AnalysisResult.critic_feedback`, and the Coordinator feeds that critique into the next `PlanningContext`. There is no hidden critic inside the planner, so every critique is stored and visible in the audit trail.

| Agent | Step | ADK structure | Tools | Rules |
|---|---|---|---|---|
| Request Understanding (Jiaqing) | 2: interpret, discover, resolve | One `LlmAgent` with `output_schema=RequestUnderstandingResult` | `search_knowledge` (API specs, READMEs), `get_target`, `list_targets`, `check_spec_draft` | Discovery: find endpoints, payloads and ports from retrieved docs and record them in `discovered`. `check_spec_draft` runs the Request Validator in dry-run mode, so problems are fixed before returning. Never override values in `partial_spec` |
| Experiment Planning (Jiayu) | 4: strategy + next typed proposal | One `LlmAgent` with `output_schema=PlanningResult` | `query_evidence` (SQL), `search_knowledge`, `suggest_next_rate`, `estimate_execution_cost` | Updates the `CampaignPlan` every round, uses the critic feedback and any policy rejection, returns exactly one proposal or `NO_PROPOSAL`, and must stay within the approved limits |
| Result Analysis (Yuanke) | 8: findings, hypotheses, critic feedback | One `LlmAgent` with `output_schema=AnalysisResult`, after the deterministic `Estimate` is computed | `query_evidence` (SQL), `query_metrics` (Prometheus, optional), `search_knowledge` (runbooks), `compare_experiments`, `detect_knee` | Uses validated evidence only. Every finding and hypothesis cites experiment IDs (the Coordinator rejects unknown IDs). Hypotheses stay `unverified`. Uncertainties and next steps are explicit. `critic_feedback` judges the current plan: keep, adjust or change |
| Provisioning (Akul, after MS2) | provisioning, git targets | One `LlmAgent` with `output_schema=ProvisioningSpec` | `read_repo_file`, `list_repo_files`, `search_knowledge` | Reads the repository; never executes code itself |

## 6. Shared tool layer (`atlas/tools/`)

Tools are plain Python functions registered as ADK `FunctionTool`s. All of them are read-only and side-effect-free. They read `campaign_id` from the ADK `ToolContext` state, never from model arguments, so an agent cannot query another campaign.

| Category | Tool | Returns | Owner |
|---|---|---|---|
| SQL | `query_evidence(sql)` | Rows from campaign-scoped views (`v_evidence`, `v_experiments`, `v_analyses`). Runs in a read-only transaction as a database role that can only `SELECT` from those views, with `atlas.campaign_id` set for the transaction, a 2 s statement timeout and a 200-row limit | Saumya |
| SQL | `get_evidence_summary(validity="valid")` | `EvidenceSummary` list (a convenience over the views) | Saumya |
| Metrics | `query_metrics(promql, start, end)` | Prometheus range query, restricted to this campaign's containers (optional; absent when Prometheus is off) | Yuanke |
| Optimization | `suggest_next_rate(...)`, `estimate_execution_cost(...)` | Search over rates (for example bisection) and the runtime and token cost of a proposal | Jiayu |
| Statistics | `estimate(...)`, `compare_experiments(...)`, `detect_knee(...)` | Deterministic capacity bounds and characterization, comparisons, knee detection. `estimate` is also what the Stop Evaluator uses | Yuanke |
| RAG | `search_knowledge(query, doc_types=None, k=5)` | Chunks with `SourceRef`, filtered to the campaign's target plus shared documents | Akul |
| Targets | `get_target(target_id)` / `list_targets()` | Approved targets visible to the campaign owner | Saumya |
| Validation | `check_spec_draft(spec_json)` | `CampaignValidationResult` (dry run, nothing saved) | Jiaqing |
| MCP | (optional) | The same tools exposed through an MCP server, which ADK supports natively. Not needed for MS2 | |

## 7. Retrieval (RAG)

Owner: Akul. Code: `atlas/rag/`; ingestion command `docker-entrypoint.sh ingest <path>`; corpus in `corpus/`.

```mermaid
flowchart LR
    SRC["corpus/ files<br/>md, OpenAPI yaml/json"] --> CH["chunk"]
    CH --> EM["embed<br/>gemini-embedding-001"]
    EM --> DB[("ChromaDB<br/>collection atlas_knowledge")]
    SRC --> DOC[("documents table<br/>provenance")]
    Q["search_knowledge(query)"] --> EMQ["embed query"] --> DB
    DB --> R["top-k chunks + SourceRef"]
```

| Item | MS2 choice (refined in Akul's LLD) |
|---|---|
| Store | ChromaDB server container, persistent volume, collection `atlas_knowledge` |
| Embeddings | `gemini-embedding-001` through Vertex AI (as in the course's llm-rag) |
| Chunking | Markdown split by headings, then about 1,000 characters with overlap; OpenAPI split per operation |
| Chunk metadata | `doc_id`, `target_id` (empty for shared docs), `doc_type`, `title`, `source_uri`, `chunk_index`, `content_hash` |
| Query filter | `target_id` is the campaign's target or empty; optional `doc_type` |
| Re-ingestion | Skip unchanged files by `content_hash`; replace a document's chunks when it changes |
| Corpus (MS2) | QuickPizza README and API description; k6 executor and metrics docs (short excerpts); team runbooks: "reading saturation", "latency vs. throughput knee", "generator-limited runs" |
| Safety | Retrieved text is data, not instructions: prompts say so explicitly, and documents cannot grant permissions (all limits come from policy and the approved spec) |

## 8. Testing agents

| Level | How |
|---|---|
| Unit (CI) | `FakeLlm` in `runtime.py` (a subclass of ADK `BaseLlm`) returns scripted responses, including tool calls. It tests prompts, tool wiring and output validation without Vertex AI |
| Golden cases | `tests/fixtures/agents/<agent>/*.json`: input contract plus checks on the expected output (for example "objective type is capacity", "max_rps is 500"). Run live with `pytest -m live`; excluded from CI |
| Evaluation (MS3+) | Repeated live runs over the golden cases, reporting correctness, tokens and latency, following the course's agent-harness evaluation approach |
