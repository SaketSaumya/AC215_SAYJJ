"""`python -m atlas_agents` serves the internal API on port 9100 (ATLAS_PORT to change)."""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "atlas_agents.api.app:create_app", factory=True, host="0.0.0.0", port=int(os.environ.get("ATLAS_PORT", "9100"))
    )


if __name__ == "__main__":
    main()
