# Public API routers

One file per owner (docs/design/api.md#ownership): `health.py`, `auth.py`, `campaigns.py`, `admin.py` (Saumya); `clarification.py` (Jiaqing); `targets.py`, `deployments.py` (Akul); `experiments.py` (Lareina); `analysis.py`, `policy.py` (Yuanke).

Routers record intent (through `workflow/commands.py`) and serve reads; they never call agents or harness. Change replies in `api/views.py`, document new fields in `api/schemas.py`, and register a new router in `routers/__init__.py`.
