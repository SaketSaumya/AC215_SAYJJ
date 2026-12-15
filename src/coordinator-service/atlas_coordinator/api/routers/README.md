# Public API routers

One file per owner ([historical API ownership](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/api.md#ownership)): `health.py`, `auth.py`, `campaigns.py`, `admin.py` (Saumya); `clarification.py` (Jiaqing); `targets.py`, `deployments.py` (Akul); `experiments.py` (Lareina); `analysis.py`, `policy.py` (Yuanke).

Routers record intent (through `workflow/commands.py`) and serve reads; they never call agents or harness. Change replies in `api/views.py`, document new fields in `api/schemas.py`, and register a new router in `routers/__init__.py`.
