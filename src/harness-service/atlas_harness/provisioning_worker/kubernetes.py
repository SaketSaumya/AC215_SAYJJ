"""Kubernetes target lifecycle. One harness replica; records survive Pod replacement.

The configured target namespace is the authority boundary. ConfigMaps contain only
resource manifests and lifecycle metadata, never the CampaignSpec/auth headers.
"""

import asyncio
import json
import time
from decimal import Decimal, InvalidOperation
import re

import httpx
from pydantic import BaseModel, Field

from atlas_contracts.compose import bundle_hash, names_for_ids
from atlas_contracts.kubernetes import check_manifests
from atlas_contracts.provisioning import (
    AuthorizedProvisioning,
    DeploymentStatus as Status,
    OrphanCleanupReply,
    ProvisioningStatus,
    ProvisioningWorkerResult,
)
from atlas_harness.executor.k6.k8s_runtime import InClusterKubeApi
from .runtime import probe_endpoint

ORPHAN_LIST_TIMEOUT_SECONDS = 15
ORPHAN_CLEANUP_TIMEOUT_SECONDS = 60
ORPHAN_BATCH_SIZE = 4


class KubernetesSettings(BaseModel):
    namespace: str = Field(default="atlas-targets", pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
    max_cpu: float = Field(default=4, gt=0)
    max_memory_mb: int = Field(default=4096, gt=0)
    readiness_timeout_seconds: float = Field(default=180, gt=0)
    poll_interval_seconds: float = Field(default=2, gt=0)


class TargetKubeApi(InClusterKubeApi):
    def _path(self, kind, name=None):
        if kind in {"deployments", "services"}:
            group = "apis/apps/v1" if kind == "deployments" else "api/v1"
            path = f"/{group}/namespaces/{self.namespace}/{kind}"
            return f"{path}/{name}" if name else path
        return super()._path(kind, name)

    async def delete_owned(self, kind, name, uid):
        response = await self._client.request(
            "DELETE",
            self._path(kind, name),
            headers=self._headers(),
            json={
                "apiVersion": "v1",
                "kind": "DeleteOptions",
                "propagationPolicy": "Foreground",
                "preconditions": {"uid": uid},
            },
        )
        if response.status_code not in (200, 202, 404):
            response.raise_for_status()

    async def close(self):
        await self._client.aclose()


def _quantity(value):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(m|Ki|Mi|Gi|Ti|k|M|G|T)?", str(value))
    if not match:
        raise ValueError("Unsupported resource quantity")
    factors = {
        None: 1,
        "m": Decimal("0.001"),
        "Ki": 1024,
        "Mi": 1024**2,
        "Gi": 1024**3,
        "Ti": 1024**4,
        "k": 1000,
        "M": 1000**2,
        "G": 1000**3,
        "T": 1000**4,
    }
    return Decimal(match[1]) * factors[match[2]]


def _contains(actual, expected):
    """Kubernetes defaults extra fields; explicitly approved fields must still match."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for k, v in expected.items():
            if k not in actual:
                return False
            if k in {"cpu", "memory", "ephemeral-storage"}:
                try:
                    if _quantity(actual[k]) != _quantity(v):
                        return False
                except (ValueError, InvalidOperation):
                    return False
            elif not _contains(actual[k], v):
                return False
        return True
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_contains(a, b) for a, b in zip(actual, expected))
        )
    return actual == expected


class KubernetesProvisioningWorker:
    def __init__(self, settings=None, kube=None, probe=probe_endpoint):
        self.settings = settings or KubernetesSettings()
        self.kube = kube or TargetKubeApi(self.settings.namespace)
        self._locks = {}
        self.probe = probe
        self._sweep_lock = asyncio.Lock()
        self._orphan_cursor = ""

    def _lock(self, project):
        return self._locks.setdefault(project, asyncio.Lock())

    def _validate(self, bundle):
        context = bundle.context
        if bundle.backend != "kubernetes" or context.namespace != self.settings.namespace:
            raise ValueError("Backend or target namespace differs from harness configuration")
        if context.service.cpu > self.settings.max_cpu or context.service.memory_mb > self.settings.max_memory_mb:
            raise ValueError("Requested CPU or memory exceeds platform limits")
        if bundle_hash(bundle.kubernetes_yaml) != bundle.bundle_sha256:
            raise ValueError("Kubernetes bundle hash mismatch")
        return check_manifests(context, bundle.kubernetes_yaml)

    def authorize(self, context, proposal):
        if proposal.status != ProvisioningStatus.PROPOSE or proposal.backend != "kubernetes":
            raise ValueError("Expected a Kubernetes proposal")
        if (proposal.campaign_id, proposal.deployment_id, proposal.service_name) != (
            context.campaign_id,
            context.deployment_id,
            names_for_ids(context.campaign_id, context.deployment_id)[1],
        ):
            raise ValueError("Proposal identity differs from coordinator context")
        bundle = AuthorizedProvisioning(
            backend="kubernetes",
            context=context,
            kubernetes_yaml=proposal.kubernetes_yaml,
            bundle_sha256=bundle_hash(proposal.kubernetes_yaml),
        )
        self._validate(bundle)
        return bundle

    def _metadata(self, project, name):
        return {
            "name": name,
            "namespace": self.settings.namespace,
            "labels": {"atlas.managed": "true", "atlas.deployment": project},
        }

    def _owned(self, obj, project):
        return _contains(obj.get("metadata", {}).get("labels", {}), self._metadata(project, "")["labels"])

    async def _create_once(self, kind, body):
        name = body["metadata"]["name"]
        existing = await self.kube.get(kind, name)
        if existing is None:
            try:
                existing = await self.kube.create(kind, body)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 409:
                    raise
                existing = await self.kube.get(kind, name)
        if existing is None or not _contains(existing, body):
            raise ValueError(f"Refusing to adopt a changed or foreign {kind} resource: {name}")
        return existing

    async def _record(self, campaign_id, deployment_id):
        project, _ = names_for_ids(campaign_id, deployment_id)
        record = await self.kube.get("configmaps", project)
        if record is None:
            return None
        if not self._owned(record, project):
            raise ValueError("Deployment record ownership mismatch")
        info = json.loads(record["data"]["record"])
        if (info["campaign_id"], info["deployment_id"]) != (campaign_id, deployment_id):
            raise ValueError("Deployment record identity mismatch")
        return info

    def _result(self, info, status, **fields):
        project, service = names_for_ids(info["campaign_id"], info["deployment_id"])
        return ProvisioningWorkerResult(
            campaign_id=info["campaign_id"],
            deployment_id=info["deployment_id"],
            status=status,
            project_name=project,
            service_name=service,
            backend="kubernetes",
            namespace=self.settings.namespace,
            **fields,
        )

    async def _marker(self, project, suffix):
        marker = await self.kube.get("configmaps", project + suffix)
        if marker and not self._owned(marker, project):
            raise ValueError("Lifecycle marker ownership mismatch")
        return marker

    async def _mark(self, project, suffix, data):
        return await self._create_once(
            "configmaps",
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": self._metadata(project, project + suffix),
                "data": data,
            },
        )

    async def get_status(self, campaign_id, deployment_id):
        info = await self._record(campaign_id, deployment_id)
        identity = info or {"campaign_id": campaign_id, "deployment_id": deployment_id}
        project, name = names_for_ids(campaign_id, deployment_id)
        if await self._marker(project, "-deleted"):
            return self._result(identity, Status.DELETED)
        if await self._marker(project, "-deleting"):
            return self._result(identity, Status.FAILED, reason="Target cleanup is pending; retry cleanup")
        if info is None:
            return None
        failure = await self._marker(project, "-failed")
        if failure:
            return self._result(info, Status.FAILED, reason=failure["data"]["reason"])
        objects = []
        for kind, desired in zip(("deployments", "services"), info["manifests"]["items"]):
            obj = await self.kube.get(kind, name)
            if obj is None:
                return self._result(info, Status.DEPLOYING)
            if not _contains(obj, desired):
                return self._result(info, Status.FAILED, reason=f"Managed {kind} configuration changed")
            objects.append(obj)
        deployment, service = objects
        status = deployment.get("status", {})
        if (
            status.get("observedGeneration", 0) >= deployment["metadata"].get("generation", 1)
            and status.get("readyReplicas", 0) == 1
            and status.get("updatedReplicas", 0) == 1
        ):
            endpoint = f"http://{name}.{self.settings.namespace}.svc.cluster.local:{info['port']}"
            if not await self.probe(endpoint, info.get("health_path"), 2):
                return self._result(info, Status.DEPLOYING)
            return self._result(
                info,
                Status.READY,
                deployment_uid=deployment["metadata"]["uid"],
                service_uid=service["metadata"]["uid"],
                service_endpoint=endpoint,
            )
        return self._result(info, Status.DEPLOYING)

    async def deploy(self, bundle):
        self._validate(bundle)
        try:
            async with asyncio.timeout(240):
                return await self._deploy(bundle)
        except (TimeoutError, httpx.HTTPError) as exc:
            code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
            return self._result(
                {"campaign_id": bundle.context.campaign_id, "deployment_id": bundle.context.deployment_id},
                Status.FAILED,
                reason=f"Kubernetes API operation failed ({code}); inspect permissions/connectivity and clean up",
            )

    async def _deploy(self, bundle):
        manifests = self._validate(bundle)
        context = bundle.context
        project, _ = names_for_ids(context.campaign_id, context.deployment_id)
        async with self._lock(project):
            # DELETE can win the lock before the first deploy has created a record.
            # Check durable retirement before writing anything, including that record.
            if await self._marker(project, "-deleting") or await self._marker(project, "-deleted"):
                return self._result(
                    {"campaign_id": context.campaign_id, "deployment_id": context.deployment_id},
                    Status.FAILED,
                    reason="Deployment has been retired; use a new deployment ID",
                )
            prior = await self._record(context.campaign_id, context.deployment_id)
            if prior and prior["hash"] != bundle.bundle_sha256:
                raise ValueError("Deployment ID already belongs to another manifest bundle")
            info = prior or {
                "campaign_id": context.campaign_id,
                "deployment_id": context.deployment_id,
                "hash": bundle.bundle_sha256,
                "port": context.campaign.target.port,
                "health_path": context.campaign.target.health_path,
                "created_at": time.time(),
                "manifests": manifests,
            }
            await self._create_once(
                "configmaps",
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": self._metadata(project, project),
                    "data": {"record": json.dumps(info)},
                },
            )
            previous = await self.get_status(context.campaign_id, context.deployment_id)
            if previous.status in {Status.READY, Status.FAILED, Status.DELETED}:
                return previous
            try:
                async with asyncio.timeout(self.settings.readiness_timeout_seconds):
                    for kind, body in zip(("deployments", "services"), manifests["items"]):
                        await self._create_once(kind, body)
                    while True:
                        result = await self.get_status(context.campaign_id, context.deployment_id)
                        if result.status != Status.DEPLOYING:
                            return result
                        await asyncio.sleep(self.settings.poll_interval_seconds)
            except TimeoutError:
                reason = "Target readiness timed out" + await self._diagnostic(project)
            except (httpx.HTTPError, ValueError) as exc:
                code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
                reason = f"Kubernetes deployment failed ({code})"
            await self._mark(project, "-failed", {"reason": reason})
            return self._result(info, Status.FAILED, reason=reason)

    async def _diagnostic(self, project):
        try:
            pods = await self.kube.list("pods", f"atlas.deployment={project}")
            for pod in pods:
                status = pod.get("status", {})
                for container in status.get("containerStatuses", []):
                    state = container.get("state", {})
                    for kind in ("waiting", "terminated"):
                        if state.get(kind, {}).get("reason"):
                            return ": " + state[kind]["reason"]
                for condition in status.get("conditions", []):
                    if condition.get("type") == "PodScheduled" and condition.get("status") == "False":
                        return ": " + condition.get("reason", "unschedulable")
        except httpx.HTTPError:
            pass
        return " (check image pull, scheduling and readiness probe)"

    async def cleanup(self, campaign_id, deployment_id, *, skip_deleted=False):
        project, name = names_for_ids(campaign_id, deployment_id)
        async with self._lock(project):
            # Recheck under the same lock as deploy, even if the sweep's snapshot
            # did not yet contain a concurrently written terminal marker.
            identity = {"campaign_id": campaign_id, "deployment_id": deployment_id}
            if await self._marker(project, "-deleted"):
                return None if skip_deleted else self._result(identity, Status.DELETED)
            info = await self._record(campaign_id, deployment_id) or identity
            # Retire unknown identities too: delayed deploy/retry must never revive them.
            await self._mark(project, "-deleting", {"state": "retired"})
            try:
                async with asyncio.timeout(45):
                    for kind in ("deployments", "services"):
                        obj = await self.kube.get(kind, name)
                        if obj:
                            if not self._owned(obj, project):
                                raise ValueError("Refusing to delete a foreign resource")
                            await self.kube.delete_owned(kind, name, obj["metadata"]["uid"])
                    while any([await self.kube.get(kind, name) for kind in ("deployments", "services")]):
                        await asyncio.sleep(self.settings.poll_interval_seconds)
                await self._mark(project, "-deleted", {"state": "deleted"})
                return self._result(info, Status.DELETED)
            except (TimeoutError, httpx.HTTPError, ValueError) as exc:
                return self._result(
                    info, Status.FAILED, reason=f"Target cleanup incomplete ({type(exc).__name__}); retry cleanup"
                )

    async def cleanup_orphans(self, request):
        # One bounded batch per sweep. No overlapping sweep queues, and rotate
        # through eligible names so persistent failures cannot starve later orphans.
        if self._sweep_lock.locked():
            return OrphanCleanupReply()
        async with self._sweep_lock:
            records = await asyncio.wait_for(
                self.kube.list("configmaps", "atlas.managed=true"), ORPHAN_LIST_TIMEOUT_SECONDS
            )
            counts = {"deleted": 0, "failed": 0, "skipped": 0}
            # The single list snapshot already includes retirement markers. Avoid
            # a GET/cleanup sequence for every historical deployment on every pass.
            deleted = {
                obj["metadata"]["name"][: -len("-deleted")]
                for obj in records
                if obj.get("metadata", {}).get("name", "").endswith("-deleted")
                and self._owned(obj, obj["metadata"]["name"][: -len("-deleted")])
            }
            candidates = []
            for record in records:
                if "record" not in record.get("data", {}):
                    continue
                name = record.get("metadata", {}).get("name", "")
                if name in deleted:
                    counts["skipped"] += 1
                    continue
                try:
                    info = json.loads(record["data"]["record"])
                    expected, _ = names_for_ids(info["campaign_id"], info["deployment_id"])
                    if name != expected or not self._owned(record, expected):
                        raise ValueError("Orphan record identity mismatch")
                    if (
                        info["campaign_id"] in request.active_campaign_ids
                        or time.time() - info["created_at"] < request.older_than_seconds
                    ):
                        counts["skipped"] += 1
                        continue
                except (ValueError, KeyError, TypeError):
                    counts["failed"] += 1
                    continue
                candidates.append((name, info))
            candidates.sort(key=lambda item: item[0])
            after = [item for item in candidates if item[0] > self._orphan_cursor]
            before = [item for item in candidates if item[0] <= self._orphan_cursor]
            batch = (after + before)[:ORPHAN_BATCH_SIZE]
            counts["skipped"] += len(candidates) - len(batch)
            if batch:
                self._orphan_cursor = batch[-1][0]

            async def clean(info):
                try:
                    # Includes lock acquisition and marker API calls, not just
                    # the 45s foreground deletion poll. 15s list + 60s batch < 90s RPC.
                    async with asyncio.timeout(ORPHAN_CLEANUP_TIMEOUT_SECONDS):
                        result = await self.cleanup(info["campaign_id"], info["deployment_id"], skip_deleted=True)
                    if result is None:
                        return "skipped"
                    return "deleted" if result.status == Status.DELETED else "failed"
                except (TimeoutError, httpx.HTTPError, ValueError):
                    return "failed"

            for outcome in await asyncio.gather(*(clean(info) for _, info in batch)):
                counts[outcome] += 1
            return OrphanCleanupReply(**counts)
