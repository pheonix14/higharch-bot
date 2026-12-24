import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = ROOT_DIR / "plugin"

for p in (str(PLUGIN_DIR), str(ROOT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)
