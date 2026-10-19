"""Internal service clients. Use ServiceGateway.call(); never import atlas_agents or atlas_harness."""

from atlas_coordinator.clients.gateway import ContractError, ServiceGateway
from atlas_coordinator.clients.http import HttpServiceClient, ServiceCallError
from atlas_coordinator.clients.stubs import StubServices

__all__ = ["ContractError", "HttpServiceClient", "ServiceCallError", "ServiceGateway", "StubServices"]
