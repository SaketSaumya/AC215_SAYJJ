"""Local source-layout imports until per-service packaging is established."""
from pathlib import Path
import sys

ROOT = Path(__file__).parent
for path in ("shared/contracts", "src/agents-service", "src/harness-service"):
    sys.path.insert(0, str(ROOT / path))
