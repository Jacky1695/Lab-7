import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
for sub in ("lab7_1", "lab7_2", "lab7_3"):
    sys.path.insert(0, str(SRC / sub))
