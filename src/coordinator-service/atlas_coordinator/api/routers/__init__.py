"""Public API routers, one file per owner. Add a router here to expose it."""

from atlas_coordinator.api.routers import (
    admin,
    analysis,
    auth,
    campaigns,
    clarification,
    deployments,
    experiments,
    flows,
    health,
    policy,
    targets,
    request_preview,
    uploads,
)

ROUTERS = [
    health.router,
    uploads.router,
    request_preview.router,
    flows.router,
    auth.router,
    campaigns.router,
    clarification.router,
    experiments.router,
    targets.router,
    deployments.router,
    analysis.router,
    policy.router,
    admin.router,
]
