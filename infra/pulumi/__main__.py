import pulumi

from foundation import build
from settings import Settings

config = pulumi.Config()
project = pulumi.Config("gcp").require("project")
settings = Settings(
    project=project, region=config.get("region") or "us-east1", mode=config.get("mode") or "reference",
    prefix=config.get("prefix") or "atlas-ms5-demo", cluster_name=config.get("clusterName") or "atlas-dev-cluster",
    repository_name=config.get("repositoryName") or "atlas-images", bucket_name=config.get("bucketName") or "",
    authorized_cidrs=tuple(config.get_object("authorizedCidrs") or []),
    subnet_cidr=config.get("subnetCidr") or "10.64.0.0/20", pods_cidr=config.get("podsCidr") or "10.80.0.0/14",
    services_cidr=config.get("servicesCidr") or "10.84.0.0/20",
    master_cidr=config.get("masterCidr") or "172.16.0.0/28",
    protect=config.get_bool("protectResources") if config.get_bool("protectResources") is not None else True,
)
for name, value in build(settings).items():
    pulumi.export(name, value)
