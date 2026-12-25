"""Create samples/sample_bracket.step (a drilled base plate and a bracket with a known gap).

Known nominal values (mm): plate 100 x 40 x 10, two dia-6 holes with pitch 60, bracket clearance 2.5.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tolstack.sample import build_sample          # noqa: E402,F401  (re-exported for the tests)

if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "samples" / "sample_bracket.step"
    print("wrote", build_sample(out))
