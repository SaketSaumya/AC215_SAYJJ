import json
from pathlib import Path
import subprocess
import sys

import pytest

from settings import Settings

ROOT = Path(__file__).resolve().parents[1]


def stack(mode):
    result = subprocess.run([sys.executable, str(ROOT / "tests/mock_program.py"), mode],
                            capture_output=True, text=True, timeout=60, check=True)
    return json.loads(result.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def created():
    return stack("create")


def resource(created, kind):
    return next(r["inputs"] for r in created["resources"] if r["type"] == kind)


def test_reference_mode_creates_no_cloud_resources():
    result = stack("reference")
    assert all(r["type"] == "pulumi:providers:gcp" for r in result["resources"])
    assert len(result["calls"]) == 3
    assert result["outputs"]["clusterName"] == "atlas-dev-cluster"
    assert result["outputs"]["artifactBucket"] == "existing-artifacts"


def test_private_autopilot_cluster_has_explicit_access_and_identity(created):
    cluster = resource(created, "gcp:container/cluster:Cluster")
    assert cluster["enableAutopilot"] and cluster["deletionProtection"]
    assert cluster["privateClusterConfig"]["enablePrivateNodes"]
    assert cluster["masterAuthorizedNetworksConfig"]["cidrBlocks"][0]["cidrBlock"] == "203.0.113.10/32"
    account = cluster["clusterAutoscaling"]["autoProvisioningDefaults"]["serviceAccount"]
    assert account.startswith("atlas-ms5-demo-nodes@")
    assert cluster["workloadIdentityConfig"]["workloadPool"] == "test-project.svc.id.goog"


def test_storage_is_private_and_not_force_destroyed(created):
    bucket = resource(created, "gcp:storage/bucket:Bucket")
    assert bucket["uniformBucketLevelAccess"] and bucket["publicAccessPrevention"] == "enforced"
    assert bucket["forceDestroy"] is False and bucket["versioning"]["enabled"]
    assert len(bucket["name"]) <= 63


def test_private_nodes_have_nat_and_repository_read_access(created):
    nat = resource(created, "gcp:compute/routerNat:RouterNat")
    assert nat["sourceSubnetworkIpRangesToNat"] == "LIST_OF_SUBNETWORKS"
    role = resource(created, "gcp:projects/iAMMember:IAMMember")
    assert role["role"] == "roles/container.defaultNodeServiceAccount"
    reader = resource(created, "gcp:artifactregistry/repositoryIamMember:RepositoryIamMember")
    assert reader["role"] == "roles/artifactregistry.reader"


def test_destroy_does_not_disable_shared_project_apis(created):
    services = [r["inputs"] for r in created["resources"] if r["type"] == "gcp:projects/service:Service"]
    assert len(services) == 7 and all(s["disableOnDestroy"] is False for s in services)


def test_outputs_contain_no_credentials(created):
    assert not any(word in key.lower() for key in created["outputs"] for word in ("token", "password", "kubeconfig"))
    assert "--project test-project" in created["outputs"]["gkeCredentialsCommand"]


@pytest.mark.parametrize("overrides", [
    {"authorized_cidrs": ()}, {"authorized_cidrs": ("0.0.0.0/0",)},
    {"pods_cidr": "10.64.0.0/14"}, {"master_cidr": "172.16.0.0/24"},
    {"prefix": "Production_Danger"}, {"project": ""}, {"region": "us-east1-b"},
    {"mode": "adopt"}, {"subnet_cidr": "8.8.8.0/24"}, {"subnet_cidr": "127.0.0.0/20"},
])
def test_unsafe_or_invalid_settings_rejected(overrides):
    values = {"project": "test-project", "mode": "create", "authorized_cidrs": ("203.0.113.10/32",)}
    with pytest.raises(ValueError):
        Settings(**(values | overrides)).validate()


def test_reference_mode_requires_explicit_bucket():
    with pytest.raises(ValueError, match="requires"):
        Settings(project="test-project").validate()
