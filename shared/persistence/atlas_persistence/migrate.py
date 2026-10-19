"""Apply the PostgreSQL migrations: `python -m atlas_persistence.migrate [URL]` (default: $ATLAS_POSTGRES_URL).

Run it once before starting coordinator replicas (the Compose `migrate` service does this). Uses Alembic with the
async driver; `upgrade()` must be called outside a running event loop (use asyncio.to_thread from async code).
"""

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

DEFAULT_URL = "postgresql+asyncpg://atlas:atlas@localhost:5432/atlas"


def alembic_config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def upgrade(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def main() -> None:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ATLAS_POSTGRES_URL", DEFAULT_URL)
    upgrade(url)
    print(f"migrated {url.rsplit('@', 1)[-1]} to head")


if __name__ == "__main__":
    main()
