"""What you actually keep, once the channel has taken its share.

A displayed price is not revenue. Two channels showing 200 and 190 are
worth 156 and 161.50 at commissions of 22 and 15 per cent, and the one that
looks worse on the shelf is the one that pays the wages. This check exists
because that inversion is invisible in every parity report.
"""

from __future__ import annotations

from decimal import Decimal

from ..findings import Finding, Severity
from ..model import Observation

CHECK_NET_INVERSION = "net-inversion"
CHECK_NO_COMMISSION = "commission-unknown"

CENT = Decimal("0.01")


def net_value(obs: Observation) -> Decimal | None:
    """The price less commission, or nothing if commission is unknown."""

    if obs.price is None or obs.commission_pct is None:
        return None
    rate = obs.commission_pct
    # Both 15 and 0.15 are written in these files. Anything at or below one
    # is read as a fraction, which is safe: no channel charges 1 per cent.
    if rate <= 1:
        rate = rate * 100
    return (obs.price * (Decimal(100) - rate) / Decimal(100)).quantize(CENT)


def check_value(
    observations: list[Observation], direct_channel: str
) -> list[Finding]:
    """Find channels that display more but hand over less."""

    findings: list[Finding] = []
    direct_name = direct_channel.strip().lower()

    missing = sorted(
        {
            o.channel
            for o in observations
            if o.commission_pct is None
            and o.price is not None
            and o.channel.strip().lower() != direct_name
        }
    )
    for channel in missing:
        findings.append(
            Finding(
                check=CHECK_NO_COMMISSION,
                severity=Severity.INFO,
                message=(
                    f"No commission given for {channel}, so what you keep from "
                    f"it is not compared. Add a commission column to see which "
                    f"channel is actually worth more."
                ),
                channel=channel,
            )
        )

    by_product: dict[tuple, list[Observation]] = {}
    for obs in observations:
        if obs.channel.strip().lower() == direct_name:
            continue
        if net_value(obs) is None:
            continue
        by_product.setdefault(obs.product, []).append(obs)

    for product, rows in sorted(by_product.items(), key=lambda item: str(item[0])):
        if len(rows) < 2:
            continue
        for higher in rows:
            for lower in rows:
                if higher.channel == lower.channel:
                    continue
                if higher.price <= lower.price:
                    continue
                higher_net = net_value(higher)
                lower_net = net_value(lower)
                if higher_net >= lower_net:
                    continue
                findings.append(
                    Finding(
                        check=CHECK_NET_INVERSION,
                        severity=Severity.WARNING,
                        message=(
                            f"{higher.channel} shows {higher.price:.2f} and "
                            f"leaves you {higher_net:.2f}; {lower.channel} shows "
                            f"{lower.price:.2f} and leaves you {lower_net:.2f}. "
                            f"The dearer shelf is the poorer sale, by "
                            f"{lower_net - higher_net:.2f} a night."
                        ),
                        row=higher.row,
                        channel=higher.channel,
                        stay_date=higher.stay_date.isoformat(),
                        room_code=higher.room_code,
                        amount=f"{lower_net - higher_net:.2f}",
                    )
                )
    return findings
