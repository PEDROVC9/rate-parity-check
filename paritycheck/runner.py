"""Runs every check over one file and returns a single report."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from .checks.availability import check_availability
from .checks.parity import check_parity
from .checks.quality import (
    check_cliffs,
    check_consistency,
    check_duplicates,
    check_freshness,
    check_prices,
)
from .checks.value import check_value
from .findings import Report
from .loader import load
from .mapping import RoomMapping, load_mapping
from .reader import build

CHECK_NAMES = (
    "freshness",
    "consistency",
    "prices",
    "duplicates",
    "cliffs",
    "parity",
    "availability",
    "value",
)

DEFAULT_TOLERANCE = Decimal("1.00")
DEFAULT_MAX_AGE_HOURS = 24.0
DEFAULT_MAX_PRICE = Decimal("100000")
DEFAULT_CLIFF_PCT = Decimal("60")


def check_file(
    path: str | Path,
    *,
    direct_channel: str = "direct",
    mapping: RoomMapping | str | Path | None = None,
    date_order: str | None = None,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    max_price: Decimal = DEFAULT_MAX_PRICE,
    cliff_pct: Decimal = DEFAULT_CLIFF_PCT,
) -> Report:
    """Open the file, run every check, and collect the findings.

    The quality checks run first and their findings are listed first, because
    they decide whether the parity verdicts below them can be believed.
    """

    if mapping is not None and not isinstance(mapping, RoomMapping):
        mapping = load_mapping(mapping)

    table = load(path)
    parsed = build(table, date_order=date_order, mapping=mapping)
    observations = parsed.observations

    report = Report(
        source=table.source,
        observation_count=len(observations),
        channels=sorted({o.channel for o in observations}),
    )
    report.extend(parsed.findings)

    report.extend(check_freshness(observations, max_age_hours))
    report.checks_run.append("freshness")

    report.extend(check_consistency(observations))
    report.checks_run.append("consistency")

    report.extend(check_prices(observations, max_price))
    report.checks_run.append("prices")

    report.extend(check_duplicates(observations))
    report.checks_run.append("duplicates")

    report.extend(check_cliffs(observations, cliff_pct))
    report.checks_run.append("cliffs")

    parity = check_parity(observations, direct_channel, tolerance)
    report.extend(parity.findings)
    report.comparisons_made = parity.compared
    report.comparisons_skipped = parity.skipped
    report.checks_run.append("parity")

    report.extend(check_availability(observations, direct_channel))
    report.checks_run.append("availability")

    report.extend(check_value(observations, direct_channel))
    report.checks_run.append("value")

    return report
