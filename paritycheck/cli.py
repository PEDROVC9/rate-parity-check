"""The command line.

Exit codes are the point of this module: 0 when nothing is wrong, 1 when
something is, 2 when the file could not be opened at all. That last one is
separate on purpose, so a nightly job can tell "your prices are fine" from
"the export did not arrive".
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal, InvalidOperation

from .errors import ParityCheckError
from .report import render_json, render_text
from .runner import (
    DEFAULT_CLIFF_PCT,
    DEFAULT_MAX_AGE_HOURS,
    DEFAULT_MAX_PRICE,
    DEFAULT_TOLERANCE,
    check_file,
)

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_UNREADABLE = 2


def _decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rate-parity-check",
        description=(
            "Compare what the OTAs charge for your rooms against what you "
            "charge, and only call it a breach when the two offers are "
            "genuinely the same."
        ),
        epilog=(
            "Exit codes: 0 nothing wrong, 1 findings, 2 the file could not "
            "be read."
        ),
    )
    parser.add_argument("path", help="CSV of rate observations")
    parser.add_argument(
        "--direct-channel",
        default="direct",
        help="the name your own booking engine goes by in the file (default: direct)",
    )
    parser.add_argument(
        "--mapping",
        help="CSV matching channel room names to your room codes",
    )
    parser.add_argument(
        "--date-order",
        choices=("DMY", "MDY"),
        help="how to read dates like 03/04/2027 when the file does not settle it",
    )
    parser.add_argument(
        "--tolerance",
        type=_decimal,
        default=DEFAULT_TOLERANCE,
        help=(
            "price difference to ignore, in the file's currency "
            f"(default: {DEFAULT_TOLERANCE})"
        ),
    )
    parser.add_argument(
        "--max-age-hours",
        type=float,
        default=DEFAULT_MAX_AGE_HOURS,
        help=(
            "how far apart captures may be before they stop being comparable "
            f"(default: {DEFAULT_MAX_AGE_HOURS:g})"
        ),
    )
    parser.add_argument(
        "--max-price",
        type=_decimal,
        default=DEFAULT_MAX_PRICE,
        help=f"above this, a price is treated as an error (default: {DEFAULT_MAX_PRICE})",
    )
    parser.add_argument(
        "--cliff-pct",
        type=_decimal,
        default=DEFAULT_CLIFF_PCT,
        help=(
            "overnight change that gets flagged, in per cent "
            f"(default: {DEFAULT_CLIFF_PCT})"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="findings to print per check before summarising (default: 10)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="leave out the notes and print only errors and warnings",
    )
    parser.add_argument("--json", action="store_true", help="print JSON instead")
    parser.add_argument(
        "--fail-on",
        choices=("error", "warning", "any"),
        default="error",
        help="what counts as a failure for the exit code (default: error)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        report = check_file(
            args.path,
            direct_channel=args.direct_channel,
            mapping=args.mapping,
            date_order=args.date_order,
            tolerance=args.tolerance,
            max_age_hours=args.max_age_hours,
            max_price=args.max_price,
            cliff_pct=args.cliff_pct,
        )
    except ParityCheckError as error:
        print(error, file=sys.stderr)
        return EXIT_UNREADABLE

    if args.json:
        print(render_json(report))
    else:
        print(render_text(report, limit=args.limit, show_info=not args.quiet))

    if args.fail_on == "error":
        return EXIT_FINDINGS if report.errors else EXIT_OK
    if args.fail_on == "warning":
        return EXIT_FINDINGS if report.errors or report.warnings else EXIT_OK
    return EXIT_FINDINGS if report.findings else EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
