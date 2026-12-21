"""Turning findings into something a revenue manager will actually read."""

from __future__ import annotations

import json
from decimal import Decimal

from .findings import Report, Severity

MARKERS = {
    Severity.ERROR: "ERROR",
    Severity.WARNING: "WARN ",
    Severity.INFO: "INFO ",
}

# One line of explanation per check, shown above its findings. Without it a
# report is a list of complaints; with it, it is an argument.
HEADLINES = {
    "undercut-by-channel": "A channel is selling your room under your own price",
    "above-direct": "Your own site is the cheapest, which is where you want it",
    "not-comparable": "Different offers, so no verdict was given",
    "no-direct-rate": "A channel has a price where you have none",
    "direct-closed-channel-open": "Commission paid for nights you could have sold free",
    "channel-closed-direct-open": "Shop windows you are not using",
    "closed-everywhere": "Nothing on sale",
    "net-inversion": "Channels that display more and pay you less",
    "commission-unknown": "Channels left out of the net comparison",
    "stale-snapshot": "Prices read at different moments",
    "freshness-unknown": "No way to tell when these prices were read",
    "mixed-tax-basis": "Prices with and without tax in the same comparison",
    "mixed-currency": "More than one currency in the same comparison",
    "implausible-price": "Numbers that cannot be a room rate",
    "price-cliff": "Rates that jump overnight",
    "duplicate-observation": "The same offer listed twice at two prices",
    "unreadable-row": "Rows that could not be read, and were skipped",
    "ambiguous-date": "Dates that could mean two different days",
    "unrecognised-term": "Terms kept as they are, and never compared",
    "unmapped-room": "Room names with no code to match them to",
    "missing-dimension": "Columns absent, so some offers only look identical",
}


def _total(report: Report, check: str) -> Decimal:
    total = Decimal("0")
    for finding in report.findings:
        if finding.check == check and finding.amount:
            total += Decimal(finding.amount)
    return total


def render_text(report: Report, *, limit: int = 10, show_info: bool = True) -> str:
    """A grouped, readable report.

    Findings are capped per check, because one misconfigured channel can
    produce a line for every night of a season, and a report nobody finishes
    reading is a report nobody acts on.
    """

    lines: list[str] = []
    lines.append(f"Rate parity check - {report.source}")
    lines.append(
        f"{report.observation_count} prices across "
        f"{len(report.channels)} channels: {', '.join(report.channels) or 'none'}"
    )
    lines.append(
        f"{report.comparisons_made} like-for-like comparisons, "
        f"{report.comparisons_skipped} offers not comparable"
    )
    lines.append("")

    groups = report.by_check()
    if not groups:
        lines.append("Nothing to report. Every channel matches your own prices.")
        return "\n".join(lines)

    for check, findings in groups.items():
        worst = max(findings, key=lambda f: f.severity.rank).severity
        if worst is Severity.INFO and not show_info:
            continue
        headline = HEADLINES.get(check, check)
        lines.append(f"{MARKERS[worst]} {check} - {headline}  ({len(findings)})")
        for finding in findings[:limit]:
            location = finding.location()
            lines.append(f"    {location}: {finding.message}")
        if len(findings) > limit:
            lines.append(f"    ... and {len(findings) - limit} more")
        lines.append("")

    lost = _total(report, "undercut-by-channel")
    if lost:
        lines.append(
            f"Across the nights in this file, the gap on undercut offers adds "
            f"up to {lost:.2f} per room night sold on those channels."
        )
    lines.append(
        f"{report.errors} errors, {report.warnings} warnings, {report.infos} notes."
    )
    return "\n".join(lines)


def render_json(report: Report) -> str:
    """The same report, for whatever runs this on a schedule."""

    payload = {
        "source": report.source,
        "observations": report.observation_count,
        "channels": report.channels,
        "comparisons_made": report.comparisons_made,
        "comparisons_skipped": report.comparisons_skipped,
        "checks_run": report.checks_run,
        "counts": {
            "error": report.errors,
            "warning": report.warnings,
            "info": report.infos,
        },
        "undercut_total": str(_total(report, "undercut-by-channel")),
        "findings": [
            {
                "check": f.check,
                "severity": f.severity.value,
                "message": f.message,
                "row": f.row,
                "channel": f.channel,
                "stay_date": f.stay_date,
                "room_code": f.room_code,
                "amount": f.amount,
            }
            for f in report.findings
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
