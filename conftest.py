"""Makes the package importable when the tests run from a clean checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
