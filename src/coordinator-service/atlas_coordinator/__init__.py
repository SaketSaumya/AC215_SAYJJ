"""ATLAS coordinator-service: the public API and the deterministic campaign workflow.

API handlers record user intent and serve reads. The workflow runtime owns every campaign transition and calls
agents-service and harness-service through internal HTTP clients (or built-in stubs while those services are
being built). See README.md for how to change the messages exchanged with the other services.
"""

__version__ = "0.1.0"
