"""One row of the file, once it means something.

Everything in here is about refusing to guess. A price that cannot be read
with certainty, a board basis nobody recognises, a date that could be two
different days: each becomes a finding rather than a value, because a parity
report built on a guess is worse than no report. It is confidently wrong in
front of a revenue manager who will act on it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .findings import Finding, Severity
from .loader import Table

CHECK_UNREADABLE = "unreadable-value"
CHECK_AMBIGUOUS_DATE = "ambiguous-date"

# Board basis. The canonical codes are the ones the industry uses; the
# aliases are what the exports actually say, in three languages.
MEAL_PLANS: dict[str, str] = {
    "ro": "RO", "roomonly": "RO", "room only": "RO", "ep": "RO",
    "europeanplan": "RO", "sa": "RO", "soloalojamiento": "RO",
    "alojamiento": "RO", "nomeal": "RO", "none": "RO",
    "bb": "BB", "bedandbreakfast": "BB", "bedbreakfast": "BB",
    "breakfast": "BB", "breakfastincluded": "BB", "cp": "BB",
    "continentalplan": "BB", "ad": "BB", "alojamientoydesayuno": "BB",
    "desayuno": "BB",
    "hb": "HB", "halfboard": "HB", "map": "HB", "mp": "HB",
    "mediapension": "HB", "demipension": "HB",
    "fb": "FB", "fullboard": "FB", "ap": "FB", "pc": "FB",
    "pensioncompleta": "FB", "pensioncomplete": "FB",
    "ai": "AI", "allinclusive": "AI", "ti": "AI", "todoincluido": "AI",
    "allin": "AI",
}

# Cancellation terms collapse to three classes. Finer distinctions exist,
# but they do not change whether two prices are the same product: a rate
# refundable until 14 days out and one refundable until 48 hours out are
# both flexible, and comparing them to a prepaid rate is the mistake.
CANCELLATION_CLASSES: dict[str, str] = {
    "flexible": "flexible", "flex": "flexible", "refundable": "flexible",
    "fullyrefundable": "flexible", "freecancellation": "flexible",
    "free": "flexible", "fc": "flexible", "cancelaciongratuita": "flexible",
    "reembolsable": "flexible", "yes": "flexible", "true": "flexible",
    "nonrefundable": "non_refundable", "nonrefund": "non_refundable",
    "norefund": "non_refundable", "nr": "non_refundable",
    "prepaid": "non_refundable", "prepay": "non_refundable",
    "advancepurchase": "non_refundable", "noreembolsable": "non_refundable",
    "nocancelable": "non_refundable", "no": "non_refundable",
    "false": "non_refundable",
    "partial": "partial", "partiallyrefundable": "partial",
    "deposit": "partial", "partialrefund": "partial",
    "parcial": "partial",
}

# Whether the number includes tax. Getting this wrong invents disparities
# at roughly the local VAT rate, which is why it is never inferred.
TAX_BASES: dict[str, str] = {
    "gross": "gross", "inclusive": "gross", "incl": "gross",
    "taxinclusive": "gross", "taxesincluded": "gross",
    "taxincluded": "gross", "conimpuestos": "gross",
    "ivaincluido": "gross", "impuestosincluidos": "gross",
    "yes": "gross", "true": "gross", "y": "gross", "1": "gross",
    "net": "net", "exclusive": "net", "excl": "net",
    "taxexclusive": "net", "taxesexcluded": "net", "taxexcluded": "net",
    "sinimpuestos": "net", "masiva": "net", "plustax": "net",
    "no": "net", "false": "net", "n": "net", "0": "net",
}

TRUE_WORDS = {"yes", "y", "true", "t", "1", "open", "available", "bookable",
              "si", "sí", "abierto", "disponible"}
FALSE_WORDS = {"no", "n", "false", "f", "0", "closed", "soldout", "sold out",
              "unavailable", "notavailable", "cerrado", "completo",
              "nodisponible"}

DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y",
    "%d.%m.%Y", "%Y%m%d", "%d/%m/%y", "%m/%d/%y",
)

DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%Y-%m-%d",
)


@dataclass(frozen=True)
class Observation:
    """One price, seen on one channel, for one night, under one set of terms.

    Two observations describe the same product only when every field from
    ``stay_date`` down to ``tax_basis`` agrees. That is what makes a price
    difference a parity breach rather than a different thing costing a
    different amount.
    """

    row: int
    channel: str
    stay_date: date
    room_code: str
    occupancy: int
    meal_plan: str
    cancellation: str
    min_nights: int
    currency: str
    tax_basis: str
    price: Decimal | None
    available: bool | None
    captured_at: datetime | None
    commission_pct: Decimal | None
    room_label: str

    @property
    def product(self) -> tuple:
        """Everything that must match before two prices are comparable."""

        return (
            self.stay_date,
            self.room_code,
            self.occupancy,
            self.meal_plan,
            self.cancellation,
            self.min_nights,
            self.currency,
            self.tax_basis,
        )

    @property
    def night(self) -> tuple[date, str]:
        """The slot a guest is shopping: one night, one kind of room."""

        return (self.stay_date, self.room_code)


PRODUCT_FIELDS = (
    ("stay_date", "stay date"),
    ("room_code", "room"),
    ("occupancy", "occupancy"),
    ("meal_plan", "board basis"),
    ("cancellation", "cancellation terms"),
    ("min_nights", "minimum stay"),
    ("currency", "currency"),
    ("tax_basis", "tax basis"),
)


def differences(a: Observation, b: Observation) -> list[str]:
    """Which attributes stop these two prices being the same product.

    Returned in plain words, because this list is the whole explanation a
    revenue manager gets for why a pair of prices was not judged.
    """

    out: list[str] = []
    for field_name, label in PRODUCT_FIELDS:
        left = getattr(a, field_name)
        right = getattr(b, field_name)
        if left != right:
            out.append(f"{label} ({left} vs {right})")
    return out


def _token(value: str) -> str:
    token = value.strip().lower()
    for junk in (" ", "_", "-", ".", "/"):
        token = token.replace(junk, "")
    return token


def parse_price(raw: str) -> Decimal | None:
    """Read a money amount without deciding what the separators mean.

    ``1.234,56`` and ``1,234.56`` are the same amount written by Spanish and
    English spreadsheets. When both separators appear the last one is the
    decimal point. When only one appears and it is followed by exactly three
    digits with digits in front of it, it is a thousands separator: ``1.234``
    is one thousand two hundred and thirty-four, not one euro twenty-three.
    A float is never used, because a cent lost to binary rounding in a parity
    report is a disparity that does not exist.
    """

    text = raw.strip()
    if not text:
        return None
    text = re.sub(r"[^\d,.\-]", "", text)
    if not text or text in {"-", ".", ","}:
        return None

    has_dot = "." in text
    has_comma = "," in text
    if has_dot and has_comma:
        decimal_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        text = text.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        head, _, tail = text.rpartition(sep)
        if len(tail) == 3 and head.lstrip("-").isdigit() and head.lstrip("-"):
            text = head + tail          # a thousands separator
        else:
            text = head + "." + tail    # a decimal point
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_date(raw: str, order: str | None = None) -> tuple[date | None, bool]:
    """Read a date, and say whether the file settled which day it is.

    The second value is True when the text could be two different real days
    and the caller has not said which order to read. 03/04/2027 is the third
    of April to most of Europe and the fourth of March to the United States,
    and a rate shop export mixes both without warning.
    """

    text = raw.strip()
    if not text:
        return None, False

    iso_like = re.fullmatch(r"(\d{4})[-/.]?(\d{2})[-/.]?(\d{2})", text)
    if iso_like:
        try:
            return date(*(int(g) for g in iso_like.groups())), False
        except ValueError:
            return None, False

    parts = re.split(r"[-/.]", text)
    ambiguous = False
    if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
        first, second = int(parts[0]), int(parts[1])
        ambiguous = 1 <= first <= 12 and 1 <= second <= 12 and first != second

    preferred: tuple[str, ...]
    if order == "DMY":
        preferred = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y")
    elif order == "MDY":
        preferred = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y")
    else:
        preferred = ()

    for fmt in preferred + DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date(), ambiguous and not order
        except ValueError:
            continue
    return None, False


def parse_datetime(raw: str) -> datetime | None:
    text = raw.strip().replace("Z", "")
    if not text:
        return None
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_bool(raw: str) -> bool | None:
    """Read availability, which arrives as a word or as a room count."""

    token = _token(raw)
    if not token:
        return None
    if token in TRUE_WORDS:
        return True
    if token in FALSE_WORDS:
        return False
    if token.lstrip("-").isdigit():
        return int(token) > 0
    return None


def parse_int(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    digits = re.sub(r"[^\d\-]", "", text)
    if not digits or digits == "-":
        return None
    try:
        return int(digits)
    except ValueError:
        return None
