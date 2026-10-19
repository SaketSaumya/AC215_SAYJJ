# Campaign workflow

`phases.py` (phases, statuses, stop reasons), `models.py` (CampaignRecord, RoundState), `engine.py` (one handler per phase, parallel round and join), `commands.py` (user intent from the API), `stop.py`, `estimate.py`, `report.py`, `views.py` (what agents and harness receive) and `runner.py` (background loop with leases). See docs/design/coordinator.md.
