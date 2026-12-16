# Campaign workflow

`phases.py` (phases, statuses, stop reasons), `models.py` (CampaignRecord, RoundState), `engine.py` (one handler per phase, parallel round and join), `commands.py` (user intent from the API), `stop.py`, `estimate.py`, `report.py`, `views.py` (what agents and harness receive) and `runner.py` (background loop with leases). See [the workflow architecture](../../../../docs/architecture.md) and the [historical coordinator design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/coordinator.md).
