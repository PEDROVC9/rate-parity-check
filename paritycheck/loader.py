"""Opening the file, before anything is asked of its contents.

Rate shop exports arrive from channel managers, from rate shopper tools and,
often enough, from somebody pasting three of those into one spreadsheet. The
file therefore has to be opened defensively: the delimiter, the encoding and
the spelling of the headers are all negotiable.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from .errors import EmptyFileError, FileFormatError

# Spanish and French Excel write CSV with semicolons, and a hotel in Ibiza is
# as likely to produce one of those as a comma-separated file.
DELIMITERS = (",", ";", "\t", "|")

# cp1252 is tried before latin-1 because it is what Excel on Windows actually
# writes, and because latin-1 decodes every byte without complaint, which
# would turn a real encoding problem into silent mojibake.
ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")

# One canonical name per column, and every spelling seen in the wild that
# means the same thing. Channel managers disagree about all of these.
HEADER_ALIASES: dict[str, str] = {
    "channel": "channel",
    "source": "channel",
    "ota": "channel",
    "site": "channel",
    "canal": "channel",
    "distributionchannel": "channel",
    "stay_date": "stay_date",
    "staydate": "stay_date",
    "date": "stay_date",
    "night": "stay_date",
    "arrival": "stay_date",
    "checkin": "stay_date",
    "fecha": "stay_date",
    "room_code": "room_code",
    "roomcode": "room_code",
    "roomtype": "room_code",
    "room_type": "room_code",
    "roomtypecode": "room_code",
    "habitacion": "room_code",
    "room_label": "room_label",
    "roomlabel": "room_label",
    "roomname": "room_label",
    "room_name": "room_label",
    "roomdescription": "room_label",
    "occupancy": "occupancy",
    "adults": "occupancy",
    "pax": "occupancy",
    "guests": "occupancy",
    "ocupacion": "occupancy",
    "meal_plan": "meal_plan",
    "mealplan": "meal_plan",
    "board": "meal_plan",
    "boardbasis": "meal_plan",
    "regimen": "meal_plan",
    "cancellation": "cancellation",
    "cancellationpolicy": "cancellation",
    "policy": "cancellation",
    "refundable": "cancellation",
    "cancelacion": "cancellation",
    "min_nights": "min_nights",
    "minnights": "min_nights",
    "minlos": "min_nights",
    "minimumstay": "min_nights",
    "los": "min_nights",
    "price": "price",
    "rate": "price",
    "amount": "price",
    "total": "price",
    "precio": "price",
    "tarifa": "price",
    "currency": "currency",
    "ccy": "currency",
    "moneda": "currency",
    "tax_basis": "tax_basis",
    "taxbasis": "tax_basis",
    "taxes": "tax_basis",
    "taxinclusive": "tax_basis",
    "inclusive": "tax_basis",
    "available": "available",
    "availability": "available",
    "isavailable": "available",
    "rooms_left": "available",
    "roomsleft": "available",
    "disponible": "available",
    "captured_at": "captured_at",
    "capturedat": "captured_at",
    "timestamp": "captured_at",
    "scraped_at": "captured_at",
    "shop_date": "captured_at",
    "retrieved": "captured_at",
    "commission_pct": "commission_pct",
    "commissionpct": "commission_pct",
    "commission": "commission_pct",
    "comision": "commission_pct",
}


@dataclass
class Table:
    """A file that opened, with its headers already made uniform."""

    source: str
    rows: list[dict[str, str]]
    columns: list[str]
    unmapped_columns: list[str]
    delimiter: str
    encoding: str

    def has(self, column: str) -> bool:
        return column in self.columns


def normalise_header(raw: str) -> str:
    """Reduce a header to a comparable token.

    Strips case, spaces, underscores, hyphens and the stray asterisks and
    parentheses that mark required fields in exports meant for humans.
    """

    token = raw.strip().lower()
    for junk in (" ", "_", "-", ".", "*", "(", ")", "[", "]", "/"):
        token = token.replace(junk, "")
    return token


def _decode(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if not raw.strip():
        raise EmptyFileError(f"{path} is empty.")
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise FileFormatError(
        f"{path} is not text in any encoding this tool tries "
        f"({', '.join(ENCODINGS)}). If it is an Excel workbook, export it as CSV."
    )


def _sniff_delimiter(sample: str) -> str:
    """Pick the delimiter that splits the header into the most columns.

    csv.Sniffer is not used: it guesses from the whole sample and is easily
    confused by free-text room names holding commas, which is the normal
    case here, not the exceptional one.
    """

    header = sample.splitlines()[0] if sample.splitlines() else ""
    best, best_count = ",", 0
    for delimiter in DELIMITERS:
        count = len(header.split(delimiter))
        if count > best_count:
            best, best_count = delimiter, count
    return best


def load(path: str | Path) -> Table:
    """Read a CSV of rate observations into uniform rows."""

    path = Path(path)
    if not path.exists():
        raise FileFormatError(f"{path} does not exist.")
    if path.suffix.lower() in {".xlsx", ".xls", ".xlsm"}:
        raise FileFormatError(
            f"{path} is an Excel workbook. Save it as CSV first: this tool "
            f"reads CSV on purpose, so that it needs nothing installed."
        )

    text, encoding = _decode(path)
    delimiter = _sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)

    try:
        header = next(reader)
    except StopIteration:  # pragma: no cover - _decode already rejects empties
        raise EmptyFileError(f"{path} is empty.") from None

    columns: list[str] = []
    unmapped: list[str] = []
    for raw in header:
        canonical = HEADER_ALIASES.get(normalise_header(raw))
        if canonical is None:
            # Kept positionally so the row dict stays aligned with the file,
            # and reported, because an unrecognised column is often a
            # recognised one spelled in a way nobody anticipated.
            placeholder = f"?{len(columns)}"
            columns.append(placeholder)
            if raw.strip():
                unmapped.append(raw.strip())
        else:
            columns.append(canonical)

    rows: list[dict[str, str]] = []
    for values in reader:
        if not any(value.strip() for value in values):
            continue  # a blank line, which Excel adds at the end
        row = {column: "" for column in columns}
        for index, value in enumerate(values):
            if index < len(columns):
                row[columns[index]] = value.strip()
        rows.append(row)

    if not rows:
        raise EmptyFileError(f"{path} has a header but no rate observations.")

    return Table(
        source=str(path),
        rows=rows,
        columns=[c for c in columns if not c.startswith("?")],
        unmapped_columns=unmapped,
        delimiter=delimiter,
        encoding=encoding,
    )
