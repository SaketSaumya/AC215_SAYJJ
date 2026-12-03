"""Fail closed on unsafe deployment readiness, active campaigns or schema mismatch."""

import argparse
import json
from pathlib import Path

from alembic.script import ScriptDirectory


def check(readiness: dict, campaigns: dict, schema: dict, migrations: Path) -> None:
    if readiness.get("status") != "ready" or readiness.get("auth_mode") != "google":
        raise ValueError("Google sign-in must be live before CD is enabled")
    if readiness.get("stubbed_services") != []:
        raise ValueError("Production must use real application services")
    count = campaigns.get("active_campaigns")
    if type(count) is not int or count < 0:
        raise ValueError("Invalid active-campaign count")
    if count:
        raise ValueError("Active campaigns exist; retry deployment after they finish")
    current = schema.get("revisions")
    if not isinstance(current, list) or not current or not all(isinstance(r, str) and r for r in current):
        raise ValueError("Database schema revision is missing or invalid")
    expected = set(ScriptDirectory(str(migrations)).get_heads())
    if not expected or set(current) != expected:
        raise ValueError(f"Database revisions {sorted(current)} do not match release heads {sorted(expected)}; "
                         "apply the reviewed migrations before deployment")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readiness", type=Path, required=True)
    parser.add_argument("--campaigns", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--migrations", type=Path,
                        default=Path(__file__).resolve().parents[2] / "shared/persistence/atlas_persistence/migrations")
    args = parser.parse_args()
    try:
        check(json.loads(args.readiness.read_text()), json.loads(args.campaigns.read_text()),
              json.loads(args.schema.read_text()), args.migrations)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
    print("Release preflight passed: Google sign-in, no active campaigns, database at release Alembic head")


if __name__ == "__main__":
    main()
