import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "common", ROOT / "services" / "simulator", ROOT / "services" / "analysis", ROOT / "services" / "api"):
    sys.path.insert(0, str(p))
