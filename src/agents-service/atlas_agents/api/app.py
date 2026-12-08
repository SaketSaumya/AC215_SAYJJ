"""agents-service internal API: one route per agent, matching coordinator-service's operations.py.

| Route (POST)                       | Agent (owner)                   | Request → reply                              |
|------------------------------------|---------------------------------|----------------------------------------------|
| /internal/v1/request-understanding | Request Understanding (Remi)    | CampaignRequest → RequestUnderstandingResult |
| /internal/v1/planning              | Experiment Planning (Lareina)   | PlanningContext → PlanningResult             |
| /internal/v1/provisioning          | Provisioning (Akul)             | ProvisioningContext → ProvisioningResult     |
| /internal/v1/analysis              | Result Analysis (Yuanke)        | AnalysisContext → AnalysisResult            |
| /internal/v1/flow-drafting         | Flow Drafting (Saumya)          | FlowDraftRequest → FlowDraftResult          |

Transport only: each route validates the shared contract and calls the component. Agents never write state.
"""

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException

from atlas_contracts.analysis import AnalysisContext, AnalysisResult
from atlas_contracts.campaign import ObjectiveType
from atlas_contracts.flow_draft import FlowDraftRequest, FlowDraftResult
from atlas_contracts.planning import PlanningContext
from atlas_contracts.provisioning import ProvisioningContext
from atlas_contracts.request import CampaignRequest

from atlas_agents import __version__
from atlas_agents.analysis.service import ResultAnalysisAgent
from atlas_agents.flow_drafting.service import FlowDraftingAgent
from atlas_agents.planning.service import ExperimentPlanningAgent
from atlas_agents.provisioning.agent import GeminiGenerator, TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_agents.runtime.config import AgentSettings, check_gemini, gemini_client
from atlas_agents.runtime.rules import RuleBasedExtractor, RuleBasedPlanningBackend

log = logging.getLogger("atlas_agents")


def build_agents(settings: AgentSettings, gemini_problem: str | None = None, *, history=None) -> dict[str, Any]:
    shares_client = settings.understanding_mode(gemini_problem) == "gemini"
    # Shared client with generous timeouts and 429/5xx retries; refuses models without a free tier
    client = gemini_client(settings) if shares_client else None
    model = settings.gemini_model
    drafting_llm = None
    if settings.understanding_mode(gemini_problem) == "gemini":
        from atlas_agents.request_understanding.agent import GeminiLLM

        understanding = RequestUnderstandingAgent(GeminiLLM(model=model, client=client))
        # Flow drafting needs a model; it shares Request Understanding's Gemini client and its availability check
        drafting_llm = GeminiLLM(model=model, client=client)
    else:
        understanding = RequestUnderstandingAgent(RuleBasedExtractor())
    rules_planner = ExperimentPlanningAgent(
        RuleBasedPlanningBackend(
            settings.planner_duration_seconds,
            settings.planner_warmup_seconds,
            settings.planner_start_rps,
            settings.planner_precision,
        )
    )
    planner = rules_planner
    if settings.planning == "gemini":
        from atlas_agents.planning.agent import GeminiPlanningBackend

        # Lareina's backend owns its 429/503 retries: same timeout and model checks, no SDK retries
        planner = ExperimentPlanningAgent(
            GeminiPlanningBackend(model=model, client=gemini_client(settings, sdk_retries=False))
        )
    if settings.provisioning == "gemini":
        from atlas_agents.request_understanding.agent import GeminiLLM

        # GeminiLLM owns retries; do not multiply them inside the SDK.
        generator = GeminiGenerator(llm=GeminiLLM(model=model, client=gemini_client(settings, sdk_retries=False)))
    else:
        generator = TemplateGenerator()
    analysis_backend = None
    if settings.analysis == "gemini":
        from atlas_agents.analysis.agent import GeminiAnalysisBackend

        # The SDK handles transient retries once, within the service deadline.
        analysis_backend = GeminiAnalysisBackend(client=gemini_client(settings), model=model)
    return {
        "understanding": understanding,
        "flow_drafting": FlowDraftingAgent(drafting_llm),
        "planning": planner,
        "capacity_planning": rules_planner,
        "provisioning": ProvisioningAgent(generator, timeout_seconds=settings.provisioning_timeout_seconds),
        "analysis": ResultAnalysisAgent(
            analysis_backend,
            history=history,
            timeout_seconds=settings.analysis_timeout_seconds,
            history_limit=settings.analysis_history_limit,
            max_output_tokens=settings.analysis_max_output_tokens,
        ),
    }


def create_app(settings: AgentSettings | None = None) -> FastAPI:
    settings = settings or AgentSettings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Checked once at start-up, and only when "auto" would otherwise pick Gemini
    wants_gemini = settings.request_understanding == "auto" and settings.gemini_available
    gemini_problem = check_gemini(settings) if wants_gemini else None
    if gemini_problem:
        log.warning("Gemini is configured but not usable, using rules for Request Understanding: %s", gemini_problem)
    history = None
    if settings.analysis_mongo_url:
        from atlas_agents.analysis.history import MongoEvidenceHistory

        history = MongoEvidenceHistory(settings.analysis_mongo_url, settings.analysis_mongo_database)
    agents = build_agents(settings, gemini_problem, history=history)
    modes = {
        "request_understanding": settings.understanding_mode(gemini_problem),
        "planning": settings.planning,
        "provisioning": settings.provisioning,
        "analysis": settings.analysis,
        "flow_drafting": "gemini" if agents["flow_drafting"].llm is not None else "unavailable",
    }
    log.info("agents-service %s ready: %s", __version__, modes)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            try:
                await agents["analysis"].aclose()
            finally:
                if history is not None:
                    await history.close()

    app = FastAPI(title="ATLAS agents-service (internal)", version=__version__, lifespan=lifespan)
    app.state.agents = agents

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict:
        return {
            "status": "ready",
            "agents": modes,
            "analysis_history": "mongodb" if history is not None else "latest-only",
            **(
                {"gemini_model": settings.gemini_model, "llm_provider": settings.llm_provider}
                if "gemini" in modes.values()
                else {}
            ),
            **({"gemini_unavailable": gemini_problem} if gemini_problem else {}),
        }

    @app.post("/internal/v1/request-understanding")
    async def request_understanding(request: CampaignRequest) -> dict:
        result = await agents["understanding"].understand(request)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/planning")
    async def planning(context: PlanningContext) -> dict:
        # Gemini handles fixed-rate characterization. Capacity search uses the rules planner's experiment history.
        planner = agents["planning"]
        if context.campaign_spec.objective.type == ObjectiveType.CAPACITY_ESTIMATION:
            planner = agents["capacity_planning"]
        result = await planner.plan(context)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/provisioning")
    async def provisioning(context: ProvisioningContext) -> dict:
        result = await agents["provisioning"].propose(context)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/flow-drafting", response_model=FlowDraftResult)
    async def flow_drafting(request: FlowDraftRequest) -> FlowDraftResult:
        return await agents["flow_drafting"].draft(request)

    @app.post("/internal/v1/analysis", response_model=AnalysisResult)
    async def analysis(
        request: AnalysisContext,
        x_campaign_id: str | None = Header(default=None),
        x_token_allowance: int | None = Header(default=None, ge=0),
    ) -> AnalysisResult:
        if x_campaign_id is not None and x_campaign_id != request.campaign_id:
            raise HTTPException(422, "X-Campaign-Id does not match the analysis campaign")
        return await agents["analysis"].analyze(request, token_allowance=x_token_allowance)

    return app
