"""Rate parity checking for hotels.

Compares what each distribution channel charges for a room against what the
hotel charges on its own site, and reports a breach only where the two
offers are the same product. Everything that is not comparable is said to be
not comparable, with the reason.

No runtime dependencies, on purpose: this is meant to run on the laptop in a
hotel back office, where installing anything is a conversation with somebody
in head office.
"""

from .errors import (
    EmptyFileError,
    FileFormatError,
    MissingColumnError,
    ParityCheckError,
)
from .findings import Finding, Report, Severity
from .runner import check_file

__version__ = "1.0.0"

__all__ = [
    "Finding",
    "Report",
    "Severity",
    "check_file",
    "ParityCheckError",
    "FileFormatError",
    "EmptyFileError",
    "MissingColumnError",
]
