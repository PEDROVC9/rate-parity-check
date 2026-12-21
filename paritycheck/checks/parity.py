"""Is a channel selling your room under your own price?

This is the only question the tool exists to answer, and almost every tool
that answers it answers it wrongly, because it compares a prepaid
room-only rate on an OTA against a flexible half-board rate on the hotel's
own site and calls the difference a breach.

So the rule here is narrow on purpose: a price difference is a breach only
when every other attribute of the two offers is identical. Everything else
is reported as not comparable, with the attribute that stopped it, and is
never counted as a breach. A report that cries wolf once is ignored
afterwards, and the one real breach in it goes unfixed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..findings import Finding, Severity
from ..model import Observation, differences

CHECK_UNDERCUT = "undercut-by-channel"
CHECK_ABOVE = "above-direct"
CHECK_NOT_COMPARABLE = "not-comparable"
CHECK_NO_DIRECT = "no-direct-rate"


@dataclass
class ParityResult:
    findings: list[Finding] = field(default_factory=list)
    compared: int = 0
    skipped: int = 0
    lost_per_night: Decimal = Decimal("0")


def _cheapest(observations: list[Observation]) -> Observation | None:
    """The price a guest would actually be offered.

    Where a channel lists the same product twice, the guest is shown the
    lower one, so that is the one parity is judged against. Zero and
    negative amounts are not prices: they are how exports write a closed
    night, and treating one as the cheapest room in the hotel would make
    every other channel look like a breach.
    """

    priced = [o for o in observations if o.price is not None and o.price > 0]
    if not priced:
        return None
    return min(priced, key=lambda o: (o.price, o.row))


def check_parity(
    observations: list[Observation],
    direct_channel: str,
    tolerance: Decimal = Decimal("1.00"),
) -> ParityResult:
    """Compare every channel price against the hotel's own, like for like."""

    result = ParityResult()
    direct_name = direct_channel.strip().lower()

    direct = [o for o in observations if o.channel.strip().lower() == direct_name]
    others = [o for o in observations if o.channel.strip().lower() != direct_name]

    if not direct:
        result.findings.append(
            Finding(
                check=CHECK_NO_DIRECT,
                severity=Severity.ERROR,
                message=(
                    f"No rows for the channel {direct_channel!r}, so there is "
                    f"nothing to compare the others against. Name your own "
                    f"booking engine with --direct-channel."
                ),
            )
        )
        return result

    by_product: dict[tuple, list[Observation]] = {}
    by_night: dict[tuple, list[Observation]] = {}
    for obs in direct:
        by_product.setdefault(obs.product, []).append(obs)
        by_night.setdefault(obs.night, []).append(obs)

    for obs in others:
        if obs.price is None or obs.price <= 0:
            continue  # a closed row: availability, not parity

        candidates = by_product.get(obs.product, [])
        match = _cheapest(candidates)

        if match is None:
            if candidates:
                # Your own rate for this exact offer exists, but it is closed
                # or priced at zero. That is reported by the availability and
                # price checks; calling it a parity breach here would be a
                # verdict against a price nobody can book.
                continue
            same_night = by_night.get(obs.night, [])
            result.skipped += 1
            if not same_night:
                result.findings.append(
                    Finding(
                        check=CHECK_NO_DIRECT,
                        severity=Severity.WARNING,
                        message=(
                            f"{obs.channel} is selling this night at "
                            f"{obs.price:.2f} {obs.currency} and your own site "
                            f"has no price for it. A guest who compares cannot "
                            f"choose you."
                        ),
                        row=obs.row,
                        channel=obs.channel,
                        stay_date=obs.stay_date.isoformat(),
                        room_code=obs.room_code,
                    )
                )
                continue

            closest = min(same_night, key=lambda c: (len(differences(obs, c)), c.row))
            reasons = differences(obs, closest)
            result.findings.append(
                Finding(
                    check=CHECK_NOT_COMPARABLE,
                    severity=Severity.INFO,
                    message=(
                        f"{obs.channel} at {obs.price:.2f} is not the same offer "
                        f"as your nearest own rate: "
                        f"{'; '.join(reasons)}. Not judged."
                    ),
                    row=obs.row,
                    channel=obs.channel,
                    stay_date=obs.stay_date.isoformat(),
                    room_code=obs.room_code,
                )
            )
            continue

        result.compared += 1
        gap = match.price - obs.price  # positive: the channel is cheaper

        if gap > tolerance:
            result.lost_per_night += gap
            result.findings.append(
                Finding(
                    check=CHECK_UNDERCUT,
                    severity=Severity.ERROR,
                    message=(
                        f"{obs.channel} sells this at {obs.price:.2f} while your "
                        f"own site asks {match.price:.2f}: {gap:.2f} "
                        f"{obs.currency} cheaper, for the identical offer. You "
                        f"pay commission to lose the direct booking."
                    ),
                    row=obs.row,
                    channel=obs.channel,
                    stay_date=obs.stay_date.isoformat(),
                    room_code=obs.room_code,
                    amount=f"{gap:.2f}",
                )
            )
        elif obs.price - match.price > tolerance:
            result.findings.append(
                Finding(
                    check=CHECK_ABOVE,
                    severity=Severity.INFO,
                    message=(
                        f"{obs.channel} asks {obs.price:.2f} against your "
                        f"{match.price:.2f}. Your own site is the cheaper place "
                        f"to book, which is where you want to be; it also means "
                        f"this channel converts less."
                    ),
                    row=obs.row,
                    channel=obs.channel,
                    stay_date=obs.stay_date.isoformat(),
                    room_code=obs.room_code,
                    amount=f"{obs.price - match.price:.2f}",
                )
            )

    return result
