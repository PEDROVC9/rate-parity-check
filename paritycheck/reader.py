"""Turning rows into observations, and saying what could not be turned.

A row that cannot be read is dropped and reported, never defaulted. The
alternative — filling in a missing board basis with the most common one, say
— produces a file that checks cleanly and a report that is quietly fiction.
"""

from __future__ import annotations

from dataclasses import dataclass

from .findings import Finding, Severity
from .loader import Table
from .mapping import RoomMapping
from .model import (
    CANCELLATION_CLASSES,
    MEAL_PLANS,
    TAX_BASES,
    Observation,
    _token,
    parse_bool,
    parse_date,
    parse_datetime,
    parse_int,
    parse_price,
)

CHECK_UNREADABLE = "unreadable-row"
CHECK_AMBIGUOUS_DATE = "ambiguous-date"
CHECK_UNKNOWN_TERM = "unrecognised-term"
CHECK_UNMAPPED_ROOM = "unmapped-room"
CHECK_MISSING_DIMENSION = "missing-dimension"

# Used when a whole column is absent from the file. Every row gets the same
# value, so comparisons still happen; the file simply does not distinguish
# on that axis, and the report says so once rather than per row.
UNSTATED = "(unstated)"

REQUIRED = ("channel", "stay_date")

# Columns whose absence changes what a parity verdict is worth, with the
# damage each absence does, in the words the report will use.
DIMENSIONS = {
    "occupancy": "Prices for one guest and for three are treated as the same product.",
    "meal_plan": "Room-only and half-board prices are treated as the same product.",
    "cancellation": "Prepaid and flexible prices are treated as the same product.",
    "tax_basis": "Prices with and without tax are treated as the same product.",
    "currency": "Prices in different currencies are treated as comparable.",
}


@dataclass
class Parsed:
    observations: list[Observation]
    findings: list[Finding]
    absent_dimensions: list[str]


def _class_of(raw: str, table: dict[str, str], default: str) -> tuple[str, bool]:
    """Map a word to its class, or keep it as its own class.

    An unrecognised board basis becomes a class of its own rather than a
    guess. It then fails to match anything, and the report says the two
    prices were not comparable because of the board basis, which is true.
    """

    token = _token(raw)
    if not token:
        return default, False
    known = table.get(token)
    if known is not None:
        return known, False
    return raw.strip().upper(), True


def build(
    table: Table,
    *,
    date_order: str | None = None,
    mapping: RoomMapping | None = None,
) -> Parsed:
    """Read every row, and collect what could not be read."""

    findings: list[Finding] = []
    observations: list[Observation] = []

    missing_required = [c for c in REQUIRED if not table.has(c)]
    if missing_required:
        from .errors import MissingColumnError

        raise MissingColumnError(
            "The file needs a "
            + " and a ".join(c.replace("_", " ") for c in missing_required)
            + " column. It has: "
            + (", ".join(table.columns) or "nothing this tool recognises")
            + "."
        )

    absent = [name for name in DIMENSIONS if not table.has(name)]
    for name in absent:
        findings.append(
            Finding(
                check=CHECK_MISSING_DIMENSION,
                severity=Severity.WARNING,
                message=(
                    f"The file has no {name.replace('_', ' ')} column. "
                    f"{DIMENSIONS[name]} Any breach below may be two different "
                    f"products rather than one product at two prices."
                ),
            )
        )

    ambiguous_dates = 0
    unknown_terms: set[str] = set()
    unmapped: set[tuple[str, str]] = set()

    for index, row in enumerate(table.rows, start=2):
        channel = row.get("channel", "").strip()
        if not channel:
            findings.append(
                Finding(
                    check=CHECK_UNREADABLE,
                    severity=Severity.WARNING,
                    message="No channel, so the price cannot be attributed. Row skipped.",
                    row=index,
                )
            )
            continue

        stay_date, ambiguous = parse_date(row.get("stay_date", ""), date_order)
        if stay_date is None:
            findings.append(
                Finding(
                    check=CHECK_UNREADABLE,
                    severity=Severity.WARNING,
                    message=(
                        f"Stay date {row.get('stay_date', '')!r} could not be read. "
                        f"Row skipped."
                    ),
                    row=index,
                    channel=channel,
                )
            )
            continue
        if ambiguous:
            ambiguous_dates += 1

        room_label = row.get("room_label", "").strip()
        room_code = row.get("room_code", "").strip()
        if not room_code and mapping is not None:
            resolved = mapping.resolve(channel, room_label)
            if resolved is not None:
                room_code = resolved
            elif room_label:
                unmapped.add((channel, room_label))
        if not room_code:
            room_code = room_label or UNSTATED

        price = parse_price(row.get("price", ""))
        available = parse_bool(row.get("available", "")) if table.has("available") else None
        if price is None and available is not False:
            findings.append(
                Finding(
                    check=CHECK_UNREADABLE,
                    severity=Severity.WARNING,
                    message=(
                        f"No readable price in {row.get('price', '')!r}, and the row "
                        f"is not marked closed. Row skipped."
                    ),
                    row=index,
                    channel=channel,
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                )
            )
            continue

        occupancy = parse_int(row.get("occupancy", "")) if table.has("occupancy") else None
        min_nights = parse_int(row.get("min_nights", "")) if table.has("min_nights") else None

        meal_plan, odd_meal = _class_of(row.get("meal_plan", ""), MEAL_PLANS, UNSTATED)
        cancellation, odd_cancel = _class_of(
            row.get("cancellation", ""), CANCELLATION_CLASSES, UNSTATED
        )
        tax_basis, odd_tax = _class_of(row.get("tax_basis", ""), TAX_BASES, UNSTATED)
        for odd, raw in (
            (odd_meal, row.get("meal_plan", "")),
            (odd_cancel, row.get("cancellation", "")),
            (odd_tax, row.get("tax_basis", "")),
        ):
            if odd:
                unknown_terms.add(raw.strip())

        currency = (row.get("currency", "").strip().upper() or UNSTATED)

        observations.append(
            Observation(
                row=index,
                channel=channel,
                stay_date=stay_date,
                room_code=room_code,
                occupancy=occupancy if occupancy is not None else -1,
                meal_plan=meal_plan,
                cancellation=cancellation,
                min_nights=min_nights if min_nights is not None else 0,
                currency=currency,
                tax_basis=tax_basis,
                price=price,
                available=available,
                captured_at=parse_datetime(row.get("captured_at", "")),
                commission_pct=parse_price(row.get("commission_pct", "")),
                room_label=room_label,
            )
        )

    if ambiguous_dates:
        findings.append(
            Finding(
                check=CHECK_AMBIGUOUS_DATE,
                severity=Severity.ERROR,
                message=(
                    f"{ambiguous_dates} stay dates could be read two ways, such as "
                    f"03/04 meaning the third of April or the fourth of March. "
                    f"Every verdict for those nights is for a night that may not "
                    f"be the one you meant. Re-run with --date-order DMY or MDY."
                ),
            )
        )

    for term in sorted(unknown_terms):
        findings.append(
            Finding(
                check=CHECK_UNKNOWN_TERM,
                severity=Severity.INFO,
                message=(
                    f"{term!r} is not a term this tool recognises, so it is kept "
                    f"as its own class. Prices carrying it will not be compared "
                    f"against anything else."
                ),
            )
        )

    for channel, label in sorted(unmapped):
        findings.append(
            Finding(
                check=CHECK_UNMAPPED_ROOM,
                severity=Severity.WARNING,
                message=(
                    f"{label!r} has no entry in the mapping file, so it cannot be "
                    f"matched to one of your room codes and is compared under its "
                    f"own name."
                ),
                channel=channel,
            )
        )

    return Parsed(observations=observations, findings=findings, absent_dimensions=absent)
