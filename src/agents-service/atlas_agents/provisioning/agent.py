"""Generators for the provisioning agent. Neither receives Docker access."""
import json
from pathlib import Path
from typing import Protocol

from atlas_contracts.compose import image_for_context, NETWORK, compose_document, deployment_names
from atlas_contracts.kubernetes import kubernetes_document
from atlas_contracts.provisioning import ProvisioningContext


class ManifestGenerator(Protocol):
    async def generate(self, context: ProvisioningContext) -> dict: ...


class TemplateGenerator:
    """Explicit offline mode: renders actual deployable configuration, without an LLM."""

    async def generate(self, context: ProvisioningContext) -> dict:
        return kubernetes_document(context) if context.backend == "kubernetes" else compose_document(context)


class GeminiGenerator:
    def __init__(self, llm=None):
        self.llm = llm

    async def generate(self, context: ProvisioningContext) -> dict:
        # Reuse the team's existing Gemini JSON adapter and retry policy.
        from atlas_agents.request_understanding.agent import GeminiLLM
        if self.llm is None:
            self.llm = GeminiLLM()
        if context.backend == "kubernetes":
            # Exact approved structure excludes workload auth headers and user prose.
            document = kubernetes_document(context)
            return await self.llm.extract(
                "Return this approved Kubernetes List as JSON exactly, with no extra resources or fields.\n"
                + json.dumps(document)
            )
        prompt = Path(__file__).with_name("prompts").joinpath("generate.md").read_text()
        # Send only deployment fields, not unrelated workload headers or user text.
        project, service = deployment_names(context)
        inputs = {
            "image": image_for_context(context),
            "container_port": context.campaign.target.port,
            "cpu": str(context.service.cpu),
            "memory_mb": context.service.memory_mb,
            "project_name": project,
            "service_name": service,
            "network_name": NETWORK,
        }
        return await self.llm.extract(prompt + "\nDeployment inputs (JSON data):\n" + json.dumps(inputs))
