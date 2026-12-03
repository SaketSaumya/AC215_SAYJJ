"""Agent -> authorization -> target lifecycle without Docker, Gemini or a cluster."""

import asyncio
from copy import deepcopy
import json

import httpx
import pytest
import yaml

from atlas_agents.provisioning.agent import TemplateGenerator, GeminiGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_contracts.compose import names_for_ids
from atlas_contracts.kubernetes import kubernetes_document
from atlas_contracts.provisioning import ProvisioningContext
from atlas_harness.provisioning_worker.kubernetes import KubernetesProvisioningWorker, KubernetesSettings, TargetKubeApi


class FakeKube:
    def __init__(self):
        self.objects = {}
        self.ready = True
        self.deleted = []
        self.uid = 0
        self.denied = None

    async def get(self, kind, name):
        return deepcopy(self.objects.get((kind, name)))

    async def create(self, kind, body):
        if kind == self.denied:
            response = httpx.Response(403, request=httpx.Request("POST", "https://kube.test"))
            response.raise_for_status()
        obj = deepcopy(body)
        self.uid += 1
        obj["metadata"].update(uid=f"uid-{self.uid}", generation=1)
        if kind == "deployments" and self.ready:
            obj["status"] = {"observedGeneration": 1, "readyReplicas": 1, "updatedReplicas": 1}
        self.objects[kind, body["metadata"]["name"]] = obj
        return deepcopy(obj)

    async def delete_owned(self, kind, name, uid):
        assert self.objects[kind, name]["metadata"]["uid"] == uid
        self.deleted.append((kind, name, uid))
        self.objects.pop((kind, name))

    async def list(self, kind, selector):
        if kind == "pods":
            return [{"status": {"containerStatuses": [{"state": {"waiting": {"reason": "ImagePullBackOff"}}}]}}]
        return [deepcopy(v) for (k, _), v in self.objects.items() if k == kind]


@pytest.fixture
def context(execution_input):
    return ProvisioningContext(
        campaign_id="campaign-1",
        deployment_id="deployment-1",
        campaign=execution_input.campaign_spec,
        backend="kubernetes",
    )


async def reachable(*args):
    return True


def worker(kube):
    return KubernetesProvisioningWorker(
        KubernetesSettings(readiness_timeout_seconds=0.03, poll_interval_seconds=0.001), kube=kube, probe=reachable
    )


async def authorized(w, context):
    proposal = await ProvisioningAgent(TemplateGenerator()).propose(context)
    assert proposal.status == "PROPOSE", proposal.reason
    assert proposal.compose_yaml is None and proposal.kubernetes_yaml
    return w.authorize(context, proposal)


def test_agent_deploy_restart_cleanup(context):
    async def scenario():
        kube = FakeKube()
        first = worker(kube)
        bundle = await authorized(first, context)
        result = await first.deploy(bundle)
        assert result.status == "READY" and result.backend == "kubernetes"
        assert result.host_endpoint is None and not result.container_ids
        assert result.service_endpoint.endswith(".atlas-targets.svc.cluster.local:80")
        assert result.deployment_uid and result.service_uid
        before = len(kube.objects)
        restarted = worker(kube)
        assert await restarted.get_status(context.campaign_id, context.deployment_id) == result
        assert await restarted.deploy(bundle) == result
        assert len(kube.objects) == before  # no replay on restart or duplicate delivery
        cleaned = await restarted.cleanup(context.campaign_id, context.deployment_id)
        assert cleaned.status == "DELETED" and len(kube.deleted) == 2
        assert (await worker(kube).get_status(context.campaign_id, context.deployment_id)).status == "DELETED"
        assert (await restarted.deploy(bundle)).status == "FAILED"  # tombstone prevents resurrection
        assert (await restarted.cleanup(context.campaign_id, context.deployment_id)).status == "DELETED"

    asyncio.run(scenario())


@pytest.mark.parametrize("mutation", ["image", "privileged", "namespace", "replicas", "service", "extra"])
def test_untrusted_manifest_rejected_without_cluster_calls(context, mutation):
    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        proposal = await ProvisioningAgent(TemplateGenerator()).propose(context)
        document = yaml.safe_load(proposal.kubernetes_yaml)
        deployment, service = document["items"]
        if mutation == "image":
            deployment["spec"]["template"]["spec"]["containers"][0]["image"] = "other:latest"
        elif mutation == "privileged":
            deployment["spec"]["template"]["spec"]["containers"][0]["securityContext"]["privileged"] = True
        elif mutation == "namespace":
            service["metadata"]["namespace"] = "atlas"
        elif mutation == "replicas":
            deployment["spec"]["replicas"] = 10
        elif mutation == "service":
            service["spec"]["type"] = "LoadBalancer"
        else:
            document["items"].append({"kind": "Secret"})
        with pytest.raises(ValueError):
            w.authorize(context, proposal.model_copy(update={"kubernetes_yaml": yaml.safe_dump(document)}))
        assert not kube.objects

    asyncio.run(scenario())


def test_namespace_cpu_limits_hash_and_identity(context):
    async def scenario():
        w = worker(FakeKube())
        bundle = await authorized(w, context)
        for update in (
            {"bundle_sha256": "0" * 64},
            {"context": context.model_copy(update={"namespace": "atlas"})},
            {"context": context.model_copy(update={"service": context.service.model_copy(update={"cpu": 8.0})})},
        ):
            with pytest.raises(ValueError):
                await w.deploy(bundle.model_copy(update=update))
        proposal = await ProvisioningAgent(TemplateGenerator()).propose(context)
        with pytest.raises(ValueError):
            w.authorize(context, proposal.model_copy(update={"campaign_id": "someone-else"}))

    asyncio.run(scenario())


def test_failure_survives_restart_and_is_cleanable(context):
    async def scenario():
        kube = FakeKube()
        kube.ready = False
        w = worker(kube)
        result = await w.deploy(await authorized(w, context))
        assert result.status == "FAILED" and "ImagePullBackOff" in result.reason
        assert (await worker(kube).get_status(context.campaign_id, context.deployment_id)).reason == result.reason
        assert (await worker(kube).cleanup(context.campaign_id, context.deployment_id)).status == "DELETED"

    asyncio.run(scenario())


def test_api_denial_is_not_ready(context):
    async def scenario():
        kube = FakeKube()
        kube.denied = "services"
        w = worker(kube)
        result = await w.deploy(await authorized(w, context))
        assert result.status == "FAILED" and "403" in result.reason
        assert (await w.cleanup(context.campaign_id, context.deployment_id)).status == "DELETED"

    asyncio.run(scenario())


def test_foreign_resource_is_not_adopted_or_deleted(context):
    async def scenario():
        kube = FakeKube()
        name = names_for_ids(context.campaign_id, context.deployment_id)[1]
        kube.objects["deployments", name] = {"metadata": {"name": name, "uid": "foreign", "labels": {}}}
        w = worker(kube)
        assert (await w.deploy(await authorized(w, context))).status == "FAILED"
        assert (await w.cleanup(context.campaign_id, context.deployment_id)).status == "FAILED"
        assert kube.objects["deployments", name]["metadata"]["uid"] == "foreign"
        assert not kube.deleted

    asyncio.run(scenario())


def test_record_does_not_contain_workload_credentials(context):
    async def scenario():
        secret_context = context.model_copy(
            update={
                "campaign": context.campaign.model_copy(
                    update={
                        "workload": context.campaign.workload.model_copy(
                            update={"headers": {"Authorization": "test-private-value"}}
                        )
                    }
                )
            }
        )
        kube = FakeKube()
        w = worker(kube)
        await w.deploy(await authorized(w, secret_context))
        assert "test-private-value" not in json.dumps(list(kube.objects.values()))

    asyncio.run(scenario())


def test_partial_create_is_recovered(context):
    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        bundle = await authorized(w, context)
        result = await w.deploy(bundle)
        kube.objects.pop(("services", result.service_name))  # interrupted/partial resource set
        result = await worker(kube).deploy(bundle)
        assert result.status == "READY"
        assert len([k for k in kube.objects if k[0] == "deployments"]) == 1

    asyncio.run(scenario())


def test_gemini_receives_only_deployment_data(context):
    class LLM:
        async def extract(self, prompt):
            assert "Authorization" not in prompt
            assert "Kubernetes List" in prompt
            return kubernetes_document(context)

    result = asyncio.run(ProvisioningAgent(GeminiGenerator(LLM())).propose(context))
    assert result.status == "PROPOSE"


def test_uid_precondition_on_delete(tmp_path):
    token = tmp_path / "token"
    token.write_text("test")
    captured = []

    def handler(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={})

    async def scenario():
        api = TargetKubeApi("atlas-targets", base_url="https://kube.test", token_path=token)
        await api._client.aclose()
        api._client = httpx.AsyncClient(base_url="https://kube.test", transport=httpx.MockTransport(handler))
        assert api._path("deployments", "test") == "/apis/apps/v1/namespaces/atlas-targets/deployments/test"
        await api.delete_owned("services", "test", "original-uid")
        await api.close()

    asyncio.run(scenario())
    assert captured[0]["preconditions"] == {"uid": "original-uid"}
    assert captured[0]["propagationPolicy"] == "Foreground"


def test_readiness_requires_reachable_service(context):
    async def unreachable(*args):
        return False

    async def scenario():
        w = worker(FakeKube())
        w.probe = unreachable
        result = await w.deploy(await authorized(w, context))
        assert result.status == "FAILED" and result.service_endpoint is None

    asyncio.run(scenario())


def test_autopilot_resource_change_is_not_silently_accepted(context):
    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        result = await w.deploy(await authorized(w, context))
        container = kube.objects["deployments", result.service_name]["spec"]["template"]["spec"]["containers"][0]
        container["resources"]["requests"]["cpu"] = "0.5"  # equivalent quantity is fine
        assert (await w.get_status(context.campaign_id, context.deployment_id)).status == "READY"
        container["resources"]["requests"]["memory"] = "1Gi"
        status = await w.get_status(context.campaign_id, context.deployment_id)
        assert status.status == "FAILED" and "changed" in status.reason

    asyncio.run(scenario())


def test_async_worker_api_routes(context, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import atlas_harness.api.app as api
    from atlas_harness.config import HarnessSettings

    kube = FakeKube()

    async def close():
        pass

    kube.close = close
    monkeypatch.setattr("atlas_harness.provisioning_worker.kubernetes.TargetKubeApi", lambda namespace: kube)
    # Inject the probe on the instantiated worker; no HTTP traffic or Docker is used.
    app = api.create_app(
        HarnessSettings(provisioning_backend="kubernetes", runtime_dir=tmp_path, probe_endpoints=False)
    )
    app.state.worker.probe = reachable
    proposal = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(context))
    with TestClient(app) as client:
        response = client.post(
            "/internal/v1/provisioning/authorize",
            json={"context": context.model_dump(mode="json"), "proposal": proposal.model_dump(mode="json")},
        )
        assert response.status_code == 200, response.text
        result = client.post("/internal/v1/deployments", json=response.json())
        assert result.status_code == 200 and result.json()["status"] == "READY"
        path = f"/internal/v1/deployments/{context.campaign_id}/{context.deployment_id}"
        assert client.get(path).json()["backend"] == "kubernetes"
        assert client.delete(path).json()["status"] == "DELETED"


def test_orphan_cleanup_uses_authoritative_inventory(context):
    from atlas_contracts.provisioning import OrphanCleanupRequest

    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        await w.deploy(await authorized(w, context))
        project, _ = names_for_ids(context.campaign_id, context.deployment_id)
        info = json.loads(kube.objects["configmaps", project]["data"]["record"])
        info["created_at"] = 0
        kube.objects["configmaps", project]["data"]["record"] = json.dumps(info)
        assert (await w.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[context.campaign_id]))).skipped == 1
        assert not kube.deleted
        assert (await w.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[]))).deleted == 1

    asyncio.run(scenario())


def test_uploaded_image_has_actionable_registry_requirement(context):
    # Common validation accepts an IMAGE_TAR; Kubernetes explicitly requires publishing it first.
    from atlas_contracts.campaign import Upload

    upload = Upload.model_validate({"kind": "image_tar", "path": "/tmp/test.tar", "sha256": "a" * 64})
    target = context.campaign.target.model_copy(update={"upload": upload, "image": None})
    ctx = context.model_copy(update={"campaign": context.campaign.model_copy(update={"target": target})})
    result = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(ctx))
    assert result.status == "FAILED" and "Artifact Registry" in result.reason


def test_unknown_cleanup_retires_identity_before_queued_deploy(context):
    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        bundle = await authorized(w, context)
        project, _ = names_for_ids(context.campaign_id, context.deployment_id)
        lock = w._lock(project)
        await lock.acquire()
        cleanup = asyncio.create_task(w.cleanup(context.campaign_id, context.deployment_id))
        await asyncio.sleep(0)  # enqueue DELETE first, before any deployment record exists
        deploy = asyncio.create_task(w.deploy(bundle))
        await asyncio.sleep(0)
        lock.release()
        assert (await cleanup).status == "DELETED"
        assert (await deploy).status == "FAILED"
        assert ("configmaps", project) not in kube.objects
        assert not any(kind in {"deployments", "services"} for kind, _ in kube.objects)
        assert ("configmaps", project + "-deleting") in kube.objects
        assert ("configmaps", project + "-deleted") in kube.objects
        restarted = worker(kube)
        assert (await restarted.get_status(context.campaign_id, context.deployment_id)).status == "DELETED"
        assert (await restarted.deploy(bundle)).status == "FAILED"

    asyncio.run(scenario())


def test_interrupted_unknown_cleanup_still_blocks_deploy(context):
    class InterruptedKube(FakeKube):
        fail_marker = True

        async def create(self, kind, body):
            if self.fail_marker and body["metadata"]["name"].endswith("-deleted"):
                response = httpx.Response(503, request=httpx.Request("POST", "https://kube.test"))
                response.raise_for_status()
            return await super().create(kind, body)

    async def scenario():
        kube = InterruptedKube()
        w = worker(kube)
        assert (await w.cleanup(context.campaign_id, context.deployment_id)).status == "FAILED"
        restarted = worker(kube)
        bundle = await authorized(restarted, context)
        assert (await restarted.deploy(bundle)).status == "FAILED"
        assert not any(kind in {"deployments", "services"} for kind, _ in kube.objects)
        kube.fail_marker = False
        assert (await restarted.cleanup(context.campaign_id, context.deployment_id)).status == "DELETED"

    asyncio.run(scenario())


async def old_deployment(w, kube, context):
    await w.deploy(await authorized(w, context))
    project, _ = names_for_ids(context.campaign_id, context.deployment_id)
    record = kube.objects["configmaps", project]
    info = json.loads(record["data"]["record"])
    info["created_at"] = 0
    record["data"]["record"] = json.dumps(info)
    return project


def test_repeated_sweep_skips_deleted_records_without_gets(context):
    from atlas_contracts.provisioning import OrphanCleanupRequest

    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        await old_deployment(w, kube, context)
        request = OrphanCleanupRequest(active_campaign_ids=[])
        assert (await w.cleanup_orphans(request)).deleted == 1
        deleted = list(kube.deleted)

        async def no_get(*args):
            raise AssertionError("A retired deployment must not trigger GETs or cleanup on later sweeps")

        kube.get = no_get
        # Terminal state survives restart; no in-memory cache is required to skip it.
        result = await worker(kube).cleanup_orphans(request)
        assert result.deleted == 0 and result.failed == 0 and result.skipped == 1
        assert kube.deleted == deleted

    asyncio.run(scenario())


def test_sweep_does_not_double_count_concurrent_cleanup(context):
    from atlas_contracts.provisioning import OrphanCleanupRequest

    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        await old_deployment(w, kube, context)
        original_list = kube.list

        async def stale_snapshot(kind, selector):
            snapshot = await original_list(kind, selector)
            await w.cleanup(context.campaign_id, context.deployment_id)
            return snapshot

        kube.list = stale_snapshot
        result = await w.cleanup_orphans(OrphanCleanupRequest(active_campaign_ids=[]))
        assert result.deleted == 0 and result.failed == 0 and result.skipped == 1

    asyncio.run(scenario())


def test_bounded_sweep_rotates_past_stuck_cleanup(context, monkeypatch):
    from atlas_contracts.provisioning import OrphanCleanupRequest
    import atlas_harness.provisioning_worker.kubernetes as module

    monkeypatch.setattr(module, "ORPHAN_CLEANUP_TIMEOUT_SECONDS", 0.03)

    async def scenario():
        kube = FakeKube()
        w = worker(kube)
        contexts = [context.model_copy(update={"deployment_id": f"deployment-{n}"}) for n in range(5)]
        projects = [(await old_deployment(w, kube, item), item) for item in contexts]
        projects.sort(key=lambda item: item[0])
        stuck_id = projects[0][1].deployment_id
        original_cleanup = w.cleanup
        cancelled = 0

        async def sometimes_stuck(campaign_id, deployment_id, **kwargs):
            nonlocal cancelled
            if deployment_id == stuck_id:
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled += 1
            return await original_cleanup(campaign_id, deployment_id, **kwargs)

        w.cleanup = sometimes_stuck
        request = OrphanCleanupRequest(active_campaign_ids=[])
        first = await asyncio.wait_for(w.cleanup_orphans(request), 1)
        assert (first.deleted, first.failed, first.skipped) == (3, 1, 1)
        assert cancelled == 1
        second = await asyncio.wait_for(w.cleanup_orphans(request), 1)
        assert (second.deleted, second.failed, second.skipped) == (1, 1, 3)
        assert cancelled == 2
        assert len(kube.deleted) == 8  # all four healthy targets' Deployments and Services

    asyncio.run(scenario())
