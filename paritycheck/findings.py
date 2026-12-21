"""What a check reports, and how findings are collected."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class Severity(enum.Enum):
    """How much a finding should stop you.

    ERROR means money is moving the wrong way right now, not that the file
    is broken. A channel selling ten euros under your own website loads into
    every report cleanly and is found at the end of the month, in the
    commission invoice.
    """

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {"error": 2, "warning": 1, "info": 0}[self.value]


@dataclass(frozen=True)
class Finding:
    """One problem, pointing at the place a human can look at.

    ``row`` is the spreadsheet row number as the person sees it in Excel:
    the header is row 1, so the first observation is row 2. Reporting a
    zero-based index here is a small cruelty that makes the report slower
    to act on.

    ``amount`` is filled in only where the finding has a number
    attached to it, so the report can total what a problem is costing
    instead of only counting how often it happens.
    """

    check: str
    severity: Severity
    message: str
    row: int | None = None
    channel: str | None = None
    stay_date: str | None = None
    room_code: str | None = None
    amount: str | None = None

    def location(self) -> str:
        parts = []
        if self.channel:
            parts.append(self.channel)
        if self.stay_date:
            parts.append(self.stay_date)
        if self.room_code:
            parts.append(self.room_code)
        if not parts:
            return "file" if self.row is None else f"row {self.row}"
        located = " / ".join(parts)
        if self.row is not None:
            return f"{located} (row {self.row})"
        return located


@dataclass
class Report:
    """Everything the checks found, in the order they found it."""

    source: str
    observation_count: int = 0
    channels: list[str] = field(default_factory=list)
    comparisons_made: int = 0
    comparisons_skipped: int = 0
    findings: list[Finding] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)

    def add(self, finding: Finding) -> None:
        self.findings.append(finding)

    def extend(self, findings: list[Finding]) -> None:
        self.findings.extend(findings)

    def count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity is severity)

    @property
    def errors(self) -> int:
        return self.count(Severity.ERROR)

    @property
    def warnings(self) -> int:
        return self.count(Severity.WARNING)

    @property
    def infos(self) -> int:
        return self.count(Severity.INFO)

    def worst(self) -> Severity | None:
        if not self.findings:
            return None
        return max((f.severity for f in self.findings), key=lambda s: s.rank)

    def by_check(self) -> dict[str, list[Finding]]:
        """Findings grouped by check, checks ordered by their worst finding.

        Grouping matters more than it looks: one misconfigured channel
        produces one finding per night for a year, and an ungrouped report
        of 365 lines gets skimmed and then ignored.
        """

        groups: dict[str, list[Finding]] = {}
        for finding in self.findings:
            groups.setdefault(finding.check, []).append(finding)
        return dict(
            sorted(
                groups.items(),
                key=lambda item: (
                    -max(f.severity.rank for f in item[1]),
                    item[0],
                ),
            )
        )
