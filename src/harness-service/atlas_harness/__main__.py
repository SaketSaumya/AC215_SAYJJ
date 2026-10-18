"""`python -m atlas_harness` serves the internal API on port 9200 (ATLAS_PORT to change)."""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "atlas_harness.api.app:create_app", factory=True, host="0.0.0.0", port=int(os.environ.get("ATLAS_PORT", "9200"))
    )


if __name__ == "__main__":
    main()
