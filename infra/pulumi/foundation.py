"""Pulumi GCP foundation. Reference mode performs lookups; create mode owns new resources."""

import pulumi
import pulumi_gcp as gcp

from settings import Settings

APIS = ("compute.googleapis.com", "container.googleapis.com", "artifactregistry.googleapis.com",
        "storage.googleapis.com", "iam.googleapis.com", "logging.googleapis.com", "monitoring.googleapis.com")


def build(settings: Settings):
    s = settings.validate()  # Refuse invalid settings before creating even a provider.
    provider = gcp.Provider("atlas-gcp", project=s.project, region=s.region)
    invoke = pulumi.InvokeOptions(provider=provider)
    if s.mode == "reference":
        cluster = gcp.container.get_cluster_output(name=s.cluster_name, location=s.region,
                                                   project=s.project, opts=invoke)
        repository = gcp.artifactregistry.get_repository_output(repository_id=s.repository_name,
                                                                location=s.region, project=s.project, opts=invoke)
        bucket = gcp.storage.get_bucket_output(name=s.bucket_name, opts=invoke)
        return {"mode": s.mode, "project": s.project, "region": s.region, "clusterName": cluster.name,
                "repositoryName": repository.repository_id, "artifactBucket": bucket.name,
                "gkeCredentialsCommand": f"gcloud container clusters get-credentials {s.cluster_name} "
                                         f"--region {s.region} --project {s.project}"}

    def options(*dependencies):
        return pulumi.ResourceOptions(provider=provider, protect=s.protect, depends_on=list(dependencies))

    apis = [gcp.projects.Service(service.split(".")[0] + "-api", project=s.project, service=service,
                                 disable_on_destroy=False, opts=options()) for service in APIS]
    network = gcp.compute.Network("network", name=f"{s.prefix}-vpc", project=s.project,
                                  auto_create_subnetworks=False, opts=options(*apis))
    subnet = gcp.compute.Subnetwork(
        "subnet", name=f"{s.prefix}-subnet", project=s.project, region=s.region, network=network.id,
        ip_cidr_range=s.subnet_cidr, private_ip_google_access=True,
        secondary_ip_ranges=[{"range_name": "pods", "ip_cidr_range": s.pods_cidr},
                             {"range_name": "services", "ip_cidr_range": s.services_cidr}], opts=options())
    router = gcp.compute.Router("router", name=f"{s.prefix}-router", project=s.project, region=s.region,
                                network=network.id, opts=options())
    nat = gcp.compute.RouterNat(
        "nat", name=f"{s.prefix}-nat", project=s.project, region=s.region, router=router.name,
        nat_ip_allocate_option="AUTO_ONLY", source_subnetwork_ip_ranges_to_nat="LIST_OF_SUBNETWORKS",
        subnetworks=[{"name": subnet.id, "source_ip_ranges_to_nats": ["ALL_IP_RANGES"]}], opts=options())
    nodes = gcp.serviceaccount.Account("nodes", project=s.project, account_id=f"{s.prefix}-nodes",
                                       display_name="ATLAS GKE nodes", opts=options(*apis))
    node_role = gcp.projects.IAMMember(
        "node-runtime", project=s.project, role="roles/container.defaultNodeServiceAccount",
        member=nodes.email.apply(lambda email: f"serviceAccount:{email}"), opts=options())
    repository = gcp.artifactregistry.Repository(
        "images", project=s.project, location=s.region, repository_id=f"{s.prefix}-images", format="DOCKER",
        description="ATLAS immutable release images", opts=options(*apis))
    reader = gcp.artifactregistry.RepositoryIamMember(
        "node-image-reader", project=s.project, location=s.region, repository=repository.name,
        role="roles/artifactregistry.reader", member=nodes.email.apply(lambda email: f"serviceAccount:{email}"),
        opts=options())
    bucket = gcp.storage.Bucket(
        "artifacts", name=f"{s.project}-{s.prefix}-artifacts", project=s.project, location=s.region,
        uniform_bucket_level_access=True, public_access_prevention="enforced", force_destroy=False,
        versioning={"enabled": True}, opts=options(*apis))
    cluster = gcp.container.Cluster(
        "cluster", name=f"{s.prefix}-cluster", project=s.project, location=s.region, enable_autopilot=True,
        deletion_protection=s.protect, network=network.id, subnetwork=subnet.id,
        release_channel={"channel": "REGULAR"},
        ip_allocation_policy={"cluster_secondary_range_name": "pods", "services_secondary_range_name": "services"},
        private_cluster_config={"enable_private_nodes": True, "enable_private_endpoint": False,
                                "master_ipv4_cidr_block": s.master_cidr},
        master_authorized_networks_config={"cidr_blocks": [
            {"cidr_block": cidr, "display_name": f"operator-{index}"}
            for index, cidr in enumerate(s.authorized_cidrs)]},
        cluster_autoscaling={"auto_provisioning_defaults": {
            "service_account": nodes.email, "oauth_scopes": ["https://www.googleapis.com/auth/cloud-platform"]}},
        workload_identity_config={"workload_pool": f"{s.project}.svc.id.goog"},
        opts=options(node_role, reader, nat))
    return {"mode": s.mode, "project": s.project, "region": s.region, "clusterName": cluster.name,
            "repositoryName": repository.repository_id, "artifactBucket": bucket.name,
            "networkName": network.name, "nodeServiceAccount": nodes.email,
            "gkeCredentialsCommand": cluster.name.apply(
                lambda name: f"gcloud container clusters get-credentials {name} "
                             f"--region {s.region} --project {s.project}")}
