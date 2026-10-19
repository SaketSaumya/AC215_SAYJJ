"""agents-service internal API: one route per agent, matching coordinator-service's operations.py.

| Route (POST)                       | Agent (owner)                   | Request → reply                              |
|------------------------------------|---------------------------------|----------------------------------------------|
| /internal/v1/request-understanding | Request Understanding (Remi)    | CampaignRequest → RequestUnderstandingResult |
| /internal/v1/planning              | Experiment Planning (Lareina)   | PlanningContext → PlanningResult             |
| /internal/v1/provisioning          | Provisioning (Akul)             | ProvisioningContext → ProvisioningResult     |
| /internal/v1/analysis              | Result Analysis (Yuanke; basic) | AnalysisRequest → AnalysisReply (draft)      |

Transport only: each route validates the shared contract and calls the component. Agents never write state.
"""

import logging
from typing import Any

from fastapi import FastAPI

from atlas_contracts.planning import PlanningContext
from atlas_contracts.provisioning import ProvisioningContext
from atlas_contracts.request import CampaignRequest

from atlas_agents import __version__
from atlas_agents.analysis.basic import analyze
from atlas_agents.planning.service import ExperimentPlanningAgent
from atlas_agents.provisioning.agent import GeminiGenerator, TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_agents.runtime.config import AgentSettings, check_gemini, gemini_client
from atlas_agents.runtime.rules import RuleBasedExtractor, RuleBasedPlanningBackend

log = logging.getLogger("atlas_agents")


def build_agents(settings: AgentSettings, gemini_problem: str | None = None) -> dict[str, Any]:
    shares_client = settings.understanding_mode(gemini_problem) == "gemini"
    # Shared client with generous timeouts and 429/5xx retries; refuses models without a free tier
    client = gemini_client(settings) if shares_client else None
    model = settings.gemini_model
    if settings.understanding_mode(gemini_problem) == "gemini":
        from atlas_agents.request_understanding.agent import GeminiLLM

        understanding = RequestUnderstandingAgent(GeminiLLM(model=model, client=client))
    else:
        understanding = RequestUnderstandingAgent(RuleBasedExtractor())
    if settings.planning == "gemini":
        from atlas_agents.planning.agent import GeminiPlanningBackend

        # Lareina's backend owns its 429/503 retries: same timeout and model checks, no SDK retries
        backend = GeminiPlanningBackend(model=model, client=gemini_client(settings, sdk_retries=False))
    else:
        backend = RuleBasedPlanningBackend(
            settings.planner_duration_seconds,
            settings.planner_warmup_seconds,
            settings.planner_start_rps,
            settings.planner_precision,
        )
    if settings.provisioning == "gemini":
        from atlas_agents.request_understanding.agent import GeminiLLM

        # GeminiLLM owns retries; do not multiply them inside the SDK.
        generator = GeminiGenerator(llm=GeminiLLM(model=model, client=gemini_client(settings, sdk_retries=False)))
    else:
        generator = TemplateGenerator()
    return {
        "understanding": understanding,
        "planning": ExperimentPlanningAgent(backend),
        "provisioning": ProvisioningAgent(generator, timeout_seconds=settings.provisioning_timeout_seconds),
    }


def create_app(settings: AgentSettings | None = None) -> FastAPI:
    settings = settings or AgentSettings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Checked once at start-up, and only when "auto" would otherwise pick Gemini
    wants_gemini = settings.request_understanding == "auto" and settings.gemini_available
    gemini_problem = check_gemini(settings) if wants_gemini else None
    if gemini_problem:
        log.warning("Gemini is configured but not usable, using rules for Request Understanding: %s", gemini_problem)
    agents = build_agents(settings, gemini_problem)
    modes = {
        "request_understanding": settings.understanding_mode(gemini_problem),
        "planning": settings.planning,
        "provisioning": settings.provisioning,
        "analysis": "rules",
    }
    log.info("agents-service %s ready: %s", __version__, modes)
    app = FastAPI(title="ATLAS agents-service (internal)", version=__version__)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict:
        return {
            "status": "ready",
            "agents": modes,
            **({"gemini_model": settings.gemini_model} if "gemini" in modes.values() else {}),
            **({"gemini_unavailable": gemini_problem} if gemini_problem else {}),
        }

    @app.post("/internal/v1/request-understanding")
    async def request_understanding(request: CampaignRequest) -> dict:
        result = await agents["understanding"].understand(request)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/planning")
    async def planning(context: PlanningContext) -> dict:
        result = await agents["planning"].plan(context)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/provisioning")
    async def provisioning(context: ProvisioningContext) -> dict:
        result = await agents["provisioning"].propose(context)
        return result.model_dump(mode="json")

    @app.post("/internal/v1/analysis")
    async def analysis(request: dict[str, Any]) -> dict:
        return analyze(request)

    return app
