"""Status Date parsing (DoD §3.1).

Accepted formats, and nothing else:
    2026-11-12      ISO, year-month-day
    12 Nov 2026     day, English month abbreviation, year (any letter case)
    11/12/2026      US month/day/year

A date that matches none of these, is not a real calendar date, or falls after
the report date is INVALID. Values are never reinterpreted (no day/month swap).
Pure standard library; does not depend on the system locale.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_TEXT = re.compile(r"(\d{1,2}) ([A-Za-z]{3}) (\d{4})")
_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


class DateStatus(str, Enum):
    VALID = "valid"
    BLANK = "blank"
    INVALID = "invalid"


@dataclass(frozen=True)
class ParsedDate:
    raw: str                 # the original cell text, unchanged
    value: date | None       # set only when status is VALID
    status: DateStatus

    @property
    def comparison_key(self) -> tuple[str, object]:
        """Key used to decide whether two rows' dates are equivalent (DoD §3.2).

        Valid dates compare by calendar date, so different formats of the same
        day are equal. Blank and invalid dates compare by trimmed raw text, so
        two *different* invalid dates are never equal, and a valid date never
        equals a blank or invalid one.
        """
        if self.status is DateStatus.VALID:
            return ("date", self.value)
        return ("text", self.raw.strip())


def _build(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _match(text: str) -> date | None:
    if m := _ISO.fullmatch(text):
        return _build(int(m[1]), int(m[2]), int(m[3]))
    if m := _TEXT.fullmatch(text):
        month = _MONTHS.get(m[2].lower())
        return _build(int(m[3]), month, int(m[1])) if month else None
    if m := _US.fullmatch(text):
        return _build(int(m[3]), int(m[1]), int(m[2]))
    return None


def parse_date(raw: str | None, report_date: date | None = None) -> ParsedDate:
    """Parse one Status Date cell.

    `report_date` is required by callers that apply DoD rules: a date after it
    is INVALID. It is optional only so the format logic can be tested alone.
    Never raises.
    """
    raw = "" if raw is None else raw
    text = " ".join(raw.split())  # trim and collapse internal whitespace
    if not text:
        return ParsedDate(raw, None, DateStatus.BLANK)
    value = _match(text)
    if value is None or (report_date is not None and value > report_date):
        return ParsedDate(raw, None, DateStatus.INVALID)
    return ParsedDate(raw, value, DateStatus.VALID)
