"""Who is open for sale, and who is not.

Parity is about price. This is about the thing that costs more and gets
noticed less: selling a night on a channel that charges commission while
your own booking engine is closed for it. Every one of those bookings was
available to you for nothing, and you bought it.
"""

from __future__ import annotations

from ..findings import Finding, Severity
from ..model import Observation

CHECK_DIRECT_CLOSED = "direct-closed-channel-open"
CHECK_CHANNEL_CLOSED = "channel-closed-direct-open"
CHECK_ALL_CLOSED = "closed-everywhere"


def _is_open(obs: Observation) -> bool | None:
    """Whether this row is sellable, where the file says so at all."""

    if obs.available is not None:
        return obs.available
    if obs.price is None:
        return None
    return True


def check_availability(
    observations: list[Observation], direct_channel: str
) -> list[Finding]:
    """Compare what is open on each channel, night by night and room by room."""

    findings: list[Finding] = []
    direct_name = direct_channel.strip().lower()

    nights: dict[tuple, list[Observation]] = {}
    for obs in observations:
        nights.setdefault(obs.night, []).append(obs)

    for (stay_date, room_code), rows in sorted(nights.items()):
        direct_rows = [o for o in rows if o.channel.strip().lower() == direct_name]
        other_rows = [o for o in rows if o.channel.strip().lower() != direct_name]
        if not direct_rows or not other_rows:
            continue

        direct_states = [_is_open(o) for o in direct_rows]
        if all(state is None for state in direct_states):
            continue
        direct_open = any(state is True for state in direct_states)

        open_channels = sorted(
            {o.channel for o in other_rows if _is_open(o) is True}
        )
        closed_channels = sorted(
            {o.channel for o in other_rows if _is_open(o) is False}
        )

        if not direct_open and open_channels:
            findings.append(
                Finding(
                    check=CHECK_DIRECT_CLOSED,
                    severity=Severity.ERROR,
                    message=(
                        f"Your own site is closed for this night while "
                        f"{', '.join(open_channels)} "
                        f"{'is' if len(open_channels) == 1 else 'are'} selling it. "
                        f"Every booking that comes in pays commission you did "
                        f"not have to pay."
                    ),
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                    row=direct_rows[0].row,
                )
            )

        if direct_open and closed_channels and not open_channels:
            findings.append(
                Finding(
                    check=CHECK_CHANNEL_CLOSED,
                    severity=Severity.WARNING,
                    message=(
                        f"You are open for this night but closed on "
                        f"{', '.join(closed_channels)}. If that was not "
                        f"deliberate it is shop window you are not using."
                    ),
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                    row=other_rows[0].row,
                )
            )

        if not direct_open and not open_channels and closed_channels:
            findings.append(
                Finding(
                    check=CHECK_ALL_CLOSED,
                    severity=Severity.INFO,
                    message=(
                        "Closed everywhere for this night. Worth confirming it "
                        "is a full house and not a stop-sell somebody left on."
                    ),
                    stay_date=stay_date.isoformat(),
                    room_code=room_code,
                )
            )

    return findings
