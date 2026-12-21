"""Whether the file is worth drawing conclusions from.

These run before anyone reads a parity verdict, because each of them can
manufacture a breach that is not there. A net rate compared against a gross
one invents a disparity the size of the local VAT rate; a snapshot taken
eleven hours apart compares this morning's price to last night's.
"""

from __future__ import annotations

from decimal import Decimal

from ..findings import Finding, Severity
from ..model import Observation

CHECK_STALE = "stale-snapshot"
CHECK_FRESHNESS_UNKNOWN = "freshness-unknown"
CHECK_MIXED_TAX = "mixed-tax-basis"
CHECK_MIXED_CURRENCY = "mixed-currency"
CHECK_IMPLAUSIBLE = "implausible-price"
CHECK_CLIFF = "price-cliff"
CHECK_DUPLICATE = "duplicate-observation"


def check_freshness(
    observations: list[Observation], max_age_hours: float = 24.0
) -> list[Finding]:
    """Flag prices captured long before the newest price in the file.

    Age is measured against the newest row rather than against the clock on
    whoever runs this. A file is a snapshot of a moment, and it should check
    the same way in April as it did when it was pulled.
    """

    findings: list[Finding] = []
    stamped = [o for o in observations if o.captured_at is not None]
    if not stamped:
        findings.append(
            Finding(
                check=CHECK_FRESHNESS_UNKNOWN,
                severity=Severity.INFO,
                message=(
                    "No capture timestamps, so there is no way to tell whether "
                    "these prices were all seen at the same moment. Parity "
                    "between prices read hours apart is not parity."
                ),
            )
        )
        return findings

    newest = max(o.captured_at for o in stamped)
    stale_by_channel: dict[str, float] = {}
    for obs in stamped:
        age = (newest - obs.captured_at).total_seconds() / 3600
        if age > max_age_hours:
            stale_by_channel[obs.channel] = max(
                stale_by_channel.get(obs.channel, 0.0), age
            )

    for channel, age in sorted(stale_by_channel.items()):
        findings.append(
            Finding(
                check=CHECK_STALE,
                severity=Severity.WARNING,
                message=(
                    f"Prices for {channel} were captured up to {age:.0f} hours "
                    f"before the newest in this file. Anything said about them "
                    f"is about a price that may no longer exist."
                ),
                channel=channel,
            )
        )
    return findings


def check_consistency(observations: list[Observation]) -> list[Finding]:
    """Flag nights where the file compares prices that are not alike."""

    findings: list[Finding] = []
    nights: dict[tuple, list[Observation]] = {}
    for obs in observations:
        if obs.price is None:
            continue
        nights.setdefault(obs.night, []).append(obs)

    for (stay_date, room_code), rows in sorted(nights.items()):
        bases = {o.tax_basis for o in rows}
        if len({b for b in bases if b in {"gross", "net"}}) > 1:
            findings.append(
                Finding(
                    check=CHECK_MIXED_TAX,
                    severity=Severity.ERROR,
                    message=(
                        "This night holds prices with tax and prices without "
                        "it. Compared directly they differ by the tax rate, "
                        "which looks exactly like a parity breach and is not "
                        "one. Put every channel on the same basis first."
                    ),
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                    row=rows[0].row,
                )
            )

        currencies = {o.currency for o in rows if o.currency != "(unstated)"}
        if len(currencies) > 1:
            findings.append(
                Finding(
                    check=CHECK_MIXED_CURRENCY,
                    severity=Severity.ERROR,
                    message=(
                        f"This night is priced in {', '.join(sorted(currencies))}. "
                        f"This tool does not convert currencies, because a rate "
                        f"it invented would make every verdict its own. Export "
                        f"one currency."
                    ),
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                    row=rows[0].row,
                )
            )

    return findings


def check_prices(
    observations: list[Observation], max_price: Decimal = Decimal("100000")
) -> list[Finding]:
    """Flag numbers that cannot be a room rate."""

    findings: list[Finding] = []
    for obs in observations:
        if obs.price is None:
            continue
        if obs.price <= 0:
            findings.append(
                Finding(
                    check=CHECK_IMPLAUSIBLE,
                    severity=Severity.WARNING,
                    message=(
                        f"A price of {obs.price:.2f} is not a rate. It is "
                        f"usually a closed night exported as a zero, which is "
                        f"why it is not read as the cheapest room in the hotel."
                    ),
                    row=obs.row,
                    channel=obs.channel,
                    stay_date=obs.stay_date.isoformat(),
                    room_code=obs.room_code,
                )
            )
        elif obs.price > max_price:
            findings.append(
                Finding(
                    check=CHECK_IMPLAUSIBLE,
                    severity=Severity.WARNING,
                    message=(
                        f"A price of {obs.price:.2f} is beyond anything this "
                        f"tool will treat as real. Check whether the amount is "
                        f"in cents rather than euros."
                    ),
                    row=obs.row,
                    channel=obs.channel,
                    stay_date=obs.stay_date.isoformat(),
                    room_code=obs.room_code,
                )
            )
    return findings


def check_cliffs(
    observations: list[Observation], threshold_pct: Decimal = Decimal("60")
) -> list[Finding]:
    """Flag a price that jumps between one night and the next.

    Real demand moves rates. It rarely trebles them overnight for the same
    room on the same channel, and when the file says it did, somebody has
    usually typed a rate into the wrong date.
    """

    findings: list[Finding] = []
    series: dict[tuple, list[Observation]] = {}
    for obs in observations:
        if obs.price is None or obs.price <= 0:
            continue
        key = (obs.channel,) + obs.product[1:]
        series.setdefault(key, []).append(obs)

    for key, rows in sorted(series.items(), key=lambda item: str(item[0])):
        rows.sort(key=lambda o: o.stay_date)
        for before, after in zip(rows, rows[1:]):
            if (after.stay_date - before.stay_date).days != 1:
                continue
            change = (after.price - before.price) / before.price * Decimal(100)
            if abs(change) < threshold_pct:
                continue
            findings.append(
                Finding(
                    check=CHECK_CLIFF,
                    severity=Severity.WARNING,
                    message=(
                        f"{before.price:.2f} on {before.stay_date.isoformat()} "
                        f"becomes {after.price:.2f} the next night, a change of "
                        f"{change:+.0f} per cent on the same channel and room. "
                        f"Worth confirming it was meant."
                    ),
                    row=after.row,
                    channel=after.channel,
                    stay_date=after.stay_date.isoformat(),
                    room_code=after.room_code,
                )
            )
    return findings


def check_duplicates(observations: list[Observation]) -> list[Finding]:
    """Flag the same offer appearing twice at two prices."""

    findings: list[Finding] = []
    seen: dict[tuple, list[Observation]] = {}
    for obs in observations:
        if obs.price is None:
            continue
        seen.setdefault((obs.channel.strip().lower(),) + obs.product, []).append(obs)

    for key, rows in sorted(seen.items(), key=lambda item: str(item[0])):
        prices = {o.price for o in rows}
        if len(prices) > 1:
            cheapest = min(prices)
            findings.append(
                Finding(
                    check=CHECK_DUPLICATE,
                    severity=Severity.WARNING,
                    message=(
                        f"The same offer appears {len(rows)} times at "
                        f"{', '.join(f'{p:.2f}' for p in sorted(prices))}. "
                        f"Parity is judged against {cheapest:.2f}, because that "
                        f"is what a guest would be shown."
                    ),
                    row=rows[0].row,
                    channel=rows[0].channel,
                    stay_date=rows[0].stay_date.isoformat(),
                    room_code=rows[0].room_code,
                )
            )
    return findings
