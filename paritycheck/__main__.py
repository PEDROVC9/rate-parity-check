"""So that `python -m paritycheck rates.csv` works without installing."""

from .cli import main

raise SystemExit(main())
