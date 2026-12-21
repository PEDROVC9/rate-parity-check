# rate-parity-check

[![tests](https://github.com/PEDROVC9/rate-parity-check/actions/workflows/tests.yml/badge.svg)](https://github.com/PEDROVC9/rate-parity-check/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![tests: 332](https://img.shields.io/badge/tests-332-success)](tests/)

Compares what the OTAs charge for your rooms against what you charge, and
**only calls it a breach when the two offers are actually the same thing**.

```bash
pip install -e .
rate-parity-check rates.csv --mapping rooms.csv
```

No runtime dependencies. It runs on the laptop in the back office.

![Two channels both 21.00 under the hotel's price. Booking.com matches on all
eight attributes and is reported as a breach. Expedia differs on board basis,
room only against bed and breakfast, and is reported as not comparable rather
than judged.](docs/comparability.svg)

## The problem this is really about

Every hotel has been sent a rate parity report that says Booking.com is
undercutting them on forty nights. Somebody spends a morning on it and finds
that thirty-eight of those nights are a prepaid room-only rate being compared
against a flexible bed-and-breakfast rate. Two different products at two
different prices, which is how prices work.

The two real breaches are in there somewhere. Nobody finds them, because
after the third false alarm the report stops being opened.

So this tool is built around a refusal. Two prices are compared **only** when
the stay date, the room, the occupancy, the board basis, the cancellation
terms, the minimum stay, the currency and the tax basis are all identical.
Anything else is reported as *not comparable*, with the attribute that
stopped it, and is never counted as a breach.

That makes the report shorter and occasionally disappointing. It also makes
it true, which is the only property that matters in something a revenue
manager is supposed to act on.

## What it looks like

![Terminal output listing two errors, a warning and a note: an undercut by
booking.com, commission paid on a night the hotel's own site was closed, a
channel that displays more and pays less, and an offer left unjudged because
the board basis differs. It exits with code 1.](docs/report.svg)

A clean file says so in four lines:

```
$ rate-parity-check examples/rates_clean.csv
Rate parity check - examples/rates_clean.csv
18 prices across 3 channels: booking.com, direct, expedia
12 like-for-like comparisons, 0 offers not comparable

Nothing to report. Every channel matches your own prices.
```

Look at the last two blocks of the report above. Expedia also shows 299.00
against the hotel's 320.00 — the same arithmetic as the real breach at the
top — and is **not** called a breach, because it is room-only against bed and
breakfast. That one line is the whole argument for this tool.

## Where it sits

![The hotel's booking engine and its channel manager or rate shopper each
produce a CSV export. Those, plus a room mapping file, go into
rate-parity-check, which produces a readable report, JSON for a scheduled job,
and an exit code.](docs/pipeline.svg)

It reads an **export**, never the OTAs themselves. There is nothing to log
in to, no rate limits, no credentials sitting in a config file, and nothing
that breaks the week Booking.com redesigns a page. Your channel manager or
your rate shopper already produces this file; so does the rate grid out of
your own booking engine.

In practice that means one of two rhythms:

- **Nightly**, against yesterday's export, with `--json` into whatever you
  already use for alerts. Exit code `1` means findings, `2` means the export
  never arrived — which is a different problem and deserves a different
  alert.
- **On demand**, before and after a rate change, when somebody has just
  touched a season's pricing and wants to know what the channels did with it.

The only thing needing upkeep is the room mapping, and that changes when your
room types change, which is roughly never.

## The room mapping is not optional

Run the same file without `--mapping`:

```
19 prices across 4 channels: booking.com, direct, expedia, hotelbeds
0 like-for-like comparisons, 13 offers not comparable
```

Zero comparisons. Booking.com calls it "Double Room with Sea View", the hotel
calls it DBLSV, and nothing matches anything, so the two real breaches vanish
and the report looks like good news.

A parity tool that silently matches rooms by fuzzy name similarity will find
breaches here. They will be a sea view compared against an interior. This one
would rather say it compared nothing.

```csv
channel,room_label,room_code
booking.com,Double Room with Sea View,DBLSV
expedia,Sea View Double,DBLSV
,Suite,SUIT
```

A row with no channel applies everywhere. A row with one wins over it, because
the same words mean different rooms on different sites.

## The input

One row per price seen: one channel, one night, one set of terms.

| Column | Needed | Notes |
|---|---|---|
| `channel` | yes | `direct` by default is your own site; change with `--direct-channel` |
| `stay_date` | yes | ISO, or anything Excel writes; see *Dates* below |
| `price` | yes unless closed | `1.234,56` and `1,234.56` are both read correctly |
| `room_code` / `room_label` | strongly | the label is matched through `--mapping` |
| `occupancy` | strongly | |
| `meal_plan` | strongly | `BB`, `half board`, `media pensión`, `todo incluido`… |
| `cancellation` | strongly | collapses to flexible, non-refundable, partial |
| `tax_basis` | strongly | `gross` / `net`, and their spellings |
| `currency` | strongly | never converted; see below |
| `min_nights` | useful | a 3-night rate is not a 1-night rate |
| `available` | useful | `yes`/`no`, or a room count |
| `captured_at` | useful | parity across prices read hours apart is not parity |
| `commission_pct` | useful | unlocks the net comparison |

Column names are matched loosely, in English and Spanish: `canal`, `tarifa`,
`regimen`, `fecha`, `Board Basis`, `OTA`, `Rooms Left` all land where they
should. An unrecognised column is reported rather than silently dropped.

**Columns marked "strongly" are strongly recommended for a reason.** If one is
absent the tool does not guess it — every row simply gets the same value, so
comparisons still happen, and the report warns once that offers differing on
that axis now look identical. You get a verdict, and you get told what it is
worth.

## What it checks

**Parity** — `undercut-by-channel` (a channel below you, like for like),
`above-direct`, `not-comparable` (with the reason), `no-direct-rate` (they
sell a night you don't).

**Availability** — `direct-closed-channel-open` (commission paid for a night
you could have sold for nothing), `channel-closed-direct-open`,
`closed-everywhere`.

**What you keep** — `net-inversion` (a channel that displays more and pays you
less, once commission is off), `commission-unknown`.

**Whether the file can be trusted** — `mixed-tax-basis`, `mixed-currency`,
`stale-snapshot`, `freshness-unknown`, `implausible-price`, `price-cliff`,
`duplicate-observation`, `unmapped-room`, `unreadable-row`, `ambiguous-date`,
`unrecognised-term`, `missing-dimension`.

Twenty-one kinds of finding in all. The last group runs first and is printed
first, because it decides whether the parity verdicts underneath are worth
reading.

## Dates

`03/04/2027` is the third of April in Europe and the fourth of March in the
United States, and rate shop exports mix both without saying so. When the file
does not settle it, this is an **error**, not a warning, and `--date-order DMY`
or `MDY` settles it. Silently picking one is how a report ends up about nights
nobody asked about.

## What it deliberately does not do

- **It does not scrape the OTAs.** It reads an export, from your channel
  manager or your rate shopper. Scraping is against their terms, breaks
  whenever a page changes, and would make the tool impossible to test.
- **It does not convert currencies.** A rate it invented would make every
  verdict its own. Two currencies on one night is an error, not a conversion.
- **It does not guess a room match.** No fuzzy name similarity. Either the
  mapping says so, or nothing is compared.
- **It does not use floating point for money.** `Decimal` throughout. A cent
  lost to binary rounding is a disparity that does not exist.
- **It does not treat zero as a price.** Exports write closed nights as
  `0.00`, and reading that as the cheapest room in the hotel makes every
  other channel look like a breach.

## Running it

```bash
rate-parity-check rates.csv --mapping rooms.csv --direct-channel "hotel website"
rate-parity-check rates.csv --quiet            # errors and warnings only
rate-parity-check rates.csv --json             # for whatever runs this nightly
rate-parity-check rates.csv --tolerance 2.00   # ignore differences under 2.00
```

Exit codes: `0` nothing wrong, `1` findings, `2` the file could not be read.
The last one is separate so a scheduled job can tell *your prices are fine*
from *the export never arrived*.

```bash
python -m paritycheck rates.csv   # works without installing
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

332 tests, run on Python 3.11 and 3.13, on Linux and Windows, on every commit.
The suite spends most of its time on the cases where the right answer is to
say nothing: the cheaper offer that is not a breach, the zero that is not a
price, the date that could be two days.

Three of those tests exist because the first version of this tool got it
wrong. It compared against a `0.00` direct rate and reported every channel as
dearer than the hotel; it reported offers as not comparable while giving an
empty list of reasons; and it printed an em dash to a console that could not
render one. The tests named after those cases are the fixes.

## Licence

MIT. Written by Pedro José Vargas Caro, who spent five seasons on the front
desk of two five-star hotels in Ibiza, watching what a distribution mistake
looks like from the side where the guest is standing.
