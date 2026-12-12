"""Validated settings; no cloud access or resource registration in this module."""

from dataclasses import dataclass
from ipaddress import ip_network
import re


@dataclass(frozen=True)
class Settings:
    project: str
    region: str = "us-east1"
    mode: str = "reference"
    prefix: str = "atlas-ms5-demo"
    cluster_name: str = "atlas-dev-cluster"
    repository_name: str = "atlas-images"
    bucket_name: str = ""
    authorized_cidrs: tuple[str, ...] = ()
    subnet_cidr: str = "10.64.0.0/20"
    pods_cidr: str = "10.80.0.0/14"
    services_cidr: str = "10.84.0.0/20"
    master_cidr: str = "172.16.0.0/28"
    protect: bool = True

    def validate(self):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", self.project):
            raise ValueError("Set a valid existing GCP project ID")
        if not re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", self.region):
            raise ValueError("Use a regional GKE location, for example us-east1")
        if self.mode not in {"reference", "create"}:
            raise ValueError("mode must be reference or create")
        if self.mode == "reference":
            if not all((self.cluster_name, self.repository_name, self.bucket_name)):
                raise ValueError("Reference mode requires clusterName, repositoryName and bucketName")
            return self
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,18}[a-z0-9]", self.prefix):
            raise ValueError("prefix must be 6–20 lowercase letters/digits/hyphens")
        if not self.authorized_cidrs:
            raise ValueError("Create mode requires authorizedCidrs for control-plane access")
        for value in self.authorized_cidrs:
            network = ip_network(value, strict=True)
            if network.version != 4 or network.prefixlen < 8:
                raise ValueError("Control-plane CIDRs must be explicit IPv4 ranges, never 0.0.0.0/0")
        networks = [ip_network(v, strict=True) for v in
                    (self.subnet_cidr, self.pods_cidr, self.services_cidr, self.master_cidr)]
        private = [ip_network(v) for v in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
        if any(n.version != 4 or not any(n.subnet_of(p) for p in private) for n in networks):
            raise ValueError("Cluster ranges must be private IPv4 networks")
        if networks[-1].prefixlen != 28:
            raise ValueError("Control-plane range must be /28")
        if any(a.overlaps(b) for i, a in enumerate(networks) for b in networks[i + 1:]):
            raise ValueError("Subnet, pod, service and control-plane ranges must not overlap")
        return self
