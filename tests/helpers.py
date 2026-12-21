"""Building observations for tests without repeating fourteen fields."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from paritycheck.model import Observation

_ROW = [1]


def obs(
    channel: str = "direct",
    price: str | None = "100.00",
    *,
    stay_date: str = "2027-07-14",
    room_code: str = "DBL",
    occupancy: int = 2,
    meal_plan: str = "BB",
    cancellation: str = "flexible",
    min_nights: int = 1,
    currency: str = "EUR",
    tax_basis: str = "gross",
    available: bool | None = None,
    captured_at: str | None = None,
    commission_pct: str | None = None,
    room_label: str = "",
    row: int | None = None,
) -> Observation:
    _ROW[0] += 1
    return Observation(
        row=row if row is not None else _ROW[0],
        channel=channel,
        stay_date=date.fromisoformat(stay_date),
        room_code=room_code,
        occupancy=occupancy,
        meal_plan=meal_plan,
        cancellation=cancellation,
        min_nights=min_nights,
        currency=currency,
        tax_basis=tax_basis,
        price=Decimal(price) if price is not None else None,
        available=available,
        captured_at=datetime.fromisoformat(captured_at) if captured_at else None,
        commission_pct=Decimal(commission_pct) if commission_pct is not None else None,
        room_label=room_label,
    )


def checks(findings) -> list[str]:
    return [f.check for f in findings]


def write(tmp_path, name: str, text: str):
    path = tmp_path / name
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path


HEADER = (
    "channel,stay_date,room_code,occupancy,meal_plan,cancellation,min_nights,"
    "price,currency,tax_basis,available,captured_at,commission_pct"
)
