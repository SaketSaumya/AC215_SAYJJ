"""`python -m atlas_coordinator` starts the API and the workflow runner on port 9000 (ATLAS_PORT to change)."""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "atlas_coordinator.api.app:create_app",
        factory=True,
        host="0.0.0.0",
        port=int(os.environ.get("ATLAS_PORT", "9000")),
    )


if __name__ == "__main__":
    main()
