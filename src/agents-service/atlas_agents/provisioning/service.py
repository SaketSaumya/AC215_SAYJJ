"""Provisioning Agent: validated context -> Compose proposal, with no side effects."""
import asyncio

import yaml

from atlas_contracts import kubernetes
from atlas_contracts.compose import check_manifests, deployment_names, validate_context
from atlas_contracts.provisioning import ProvisioningContext, ProvisioningResult, ProvisioningStatus
from .agent import GeminiGenerator, ManifestGenerator


class ProvisioningAgent:
    def __init__(self, generator: ManifestGenerator | None = None, timeout_seconds: float = 240):
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.generator = generator if generator is not None else GeminiGenerator()
        self.timeout_seconds = timeout_seconds

    async def propose(self, context: ProvisioningContext) -> ProvisioningResult:
        try:
            validator = kubernetes.validate_context if context.backend == "kubernetes" else validate_context
            checker = kubernetes.check_manifests if context.backend == "kubernetes" else check_manifests
            validator(context)
            document = await asyncio.wait_for(self.generator.generate(context), self.timeout_seconds)
            manifest = yaml.safe_dump(document, sort_keys=False)
            checker(context, manifest)
            return ProvisioningResult(
                campaign_id=context.campaign_id, deployment_id=context.deployment_id,
                status=ProvisioningStatus.PROPOSE, backend=context.backend,
                **{("kubernetes_yaml" if context.backend == "kubernetes" else "compose_yaml"): manifest},
                service_name=deployment_names(context)[1],
            )
        except TimeoutError:
            reason = "Manifest generation timed out"
        except ValueError as exc:
            reason = str(exc)
        except Exception as exc:
            # SDK errors may contain request/credential details; expose the category only.
            reason = f"Manifest generation failed ({type(exc).__name__})"
        return ProvisioningResult(campaign_id=context.campaign_id, deployment_id=context.deployment_id,
                                  status=ProvisioningStatus.FAILED, backend=context.backend, reason=reason)
