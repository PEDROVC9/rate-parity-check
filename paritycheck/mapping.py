"""Matching what a channel calls a room to what the hotel calls it.

Nothing in a parity report means anything until this is right. Booking.com's
"Double Room with Sea View" and the hotel's DBLSV are the same room; its
"Superior Double Room" is not, and comparing them produces a disparity that
is really just a better room costing more.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import MissingColumnError
from .loader import Table, load


def normalise_label(raw: str) -> str:
    """Reduce a room name to something two files can agree on."""

    token = raw.strip().lower()
    for junk in ("-", "_", ",", ".", "(", ")", "/", "  "):
        token = token.replace(junk, " ")
    return " ".join(token.split())


@dataclass
class RoomMapping:
    """Channel room names to hotel room codes.

    A mapping is per channel on purpose. The same words mean different rooms
    on different channels, and a mapping that ignores the channel is how a
    sea view gets compared to an interior.
    """

    by_channel: dict[tuple[str, str], str] = field(default_factory=dict)
    by_label: dict[str, str] = field(default_factory=dict)
    known_codes: set[str] = field(default_factory=set)

    def resolve(self, channel: str, label: str) -> str | None:
        if not label.strip():
            return None
        key = normalise_label(label)
        exact = self.by_channel.get((channel.strip().lower(), key))
        if exact is not None:
            return exact
        # A mapping row with no channel applies everywhere, which is how
        # most hotels write the first version of this file.
        return self.by_label.get(key)

    def __bool__(self) -> bool:
        return bool(self.by_channel or self.by_label)


def load_mapping(path) -> RoomMapping:
    """Read a mapping file of channel, room label and room code."""

    table: Table = load(path)
    if not table.has("room_code") or not table.has("room_label"):
        raise MissingColumnError(
            f"{table.source} needs a room label column and a room code column. "
            f"It has: {', '.join(table.columns) or 'nothing this tool recognises'}."
        )

    mapping = RoomMapping()
    for row in table.rows:
        code = row.get("room_code", "").strip()
        label = row.get("room_label", "").strip()
        if not code or not label:
            continue
        mapping.known_codes.add(code)
        key = normalise_label(label)
        channel = row.get("channel", "").strip().lower()
        if channel:
            mapping.by_channel[(channel, key)] = code
        else:
            mapping.by_label[key] = code
    return mapping
