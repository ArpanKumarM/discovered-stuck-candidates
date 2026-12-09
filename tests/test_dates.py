import csv
from datetime import date
from pathlib import Path

import pytest

from stuck_report.dates import DateStatus, parse_date

REPORT_DATE = date(2026, 12, 1)
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample.csv"


@pytest.mark.parametrize("raw, expected", [
    ("2026-11-12", date(2026, 11, 12)),
    ("2026-1-5", date(2026, 1, 5)),
    ("12 Nov 2026", date(2026, 11, 12)),
    ("1 Nov 2026", date(2026, 11, 1)),
    ("12 nov 2026", date(2026, 11, 12)),
    ("12 NOV 2026", date(2026, 11, 12)),
    ("11/12/2026", date(2026, 11, 12)),   # US month first (DoD AC2: line 9)
    ("1/5/2026", date(2026, 1, 5)),
    ("  2026-11-12  ", date(2026, 11, 12)),
    ("12  Nov   2026", date(2026, 11, 12)),
    ("2024-02-29", date(2024, 2, 29)),    # leap day
])
def test_valid_formats(raw, expected):
    parsed = parse_date(raw, REPORT_DATE)
    assert parsed.status is DateStatus.VALID
    assert parsed.value == expected
    assert parsed.raw == raw               # raw text kept unchanged


@pytest.mark.parametrize("raw", ["", "   ", None])
def test_blank(raw):
    parsed = parse_date(raw, REPORT_DATE)
    assert parsed.status is DateStatus.BLANK
    assert parsed.value is None


@pytest.mark.parametrize("raw", [
    "13/01/2026",      # month 13: never swapped to day/month (AC16)
    "2026-02-30",      # impossible date (AC16)
    "2025-02-29",      # not a leap year
    "31/31/2026",
    "99/99/2026",
    "11/12/26",        # two-digit year
    "12-11-2026",
    "2026/11/12",
    "Nov 12 2026",
    "12 November 2026",
    "12 Sept 2026",
    "12 Xyz 2026",
    "2026-11-12T10:00",
    "yesterday",
    "N/A",
])
def test_invalid_formats(raw):
    parsed = parse_date(raw, REPORT_DATE)
    assert parsed.status is DateStatus.INVALID
    assert parsed.value is None


def test_future_date_is_invalid_only_relative_to_report_date():
    assert parse_date("2026-12-01", REPORT_DATE).status is DateStatus.VALID   # same day ok
    assert parse_date("2026-12-02", REPORT_DATE).status is DateStatus.INVALID
    assert parse_date("12/02/2026", REPORT_DATE).status is DateStatus.INVALID
    # format-only parsing when no report date is given
    assert parse_date("2026-12-02").status is DateStatus.VALID


def test_equivalent_formats_compare_equal():
    keys = {parse_date(r, REPORT_DATE).comparison_key
            for r in ("2026-11-12", "12 Nov 2026", "11/12/2026", " 2026-11-12 ")}
    assert len(keys) == 1


def test_different_invalid_dates_are_not_equivalent():          # AC14a
    a = parse_date("31/31/2026", REPORT_DATE)
    b = parse_date("99/99/2026", REPORT_DATE)
    assert a.comparison_key != b.comparison_key


def test_identical_invalid_dates_are_equivalent():              # AC14a
    a = parse_date("31/31/2026", REPORT_DATE)
    b = parse_date(" 31/31/2026", REPORT_DATE)
    assert a.comparison_key == b.comparison_key


def test_valid_never_equals_blank_or_invalid():
    valid = parse_date("2026-11-12", REPORT_DATE).comparison_key
    assert valid != parse_date("", REPORT_DATE).comparison_key
    assert valid != parse_date("2026-11-12x", REPORT_DATE).comparison_key


def test_two_blanks_are_equivalent():
    assert parse_date("", REPORT_DATE).comparison_key == parse_date("  ", REPORT_DATE).comparison_key


def test_future_dates_compare_by_text_since_invalid():
    # Matches DoD: only *valid* dates compare by calendar date.
    a = parse_date("2026-12-15", REPORT_DATE)
    b = parse_date("12/15/2026", REPORT_DATE)
    assert a.comparison_key != b.comparison_key


def test_sample_file_date_formats():                            # AC2
    with SAMPLE.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 47
    parsed = {i + 2: parse_date(r["Status Date"], REPORT_DATE) for i, r in enumerate(rows)}
    blanks = sorted(line for line, p in parsed.items() if p.status is DateStatus.BLANK)
    invalid = [line for line, p in parsed.items() if p.status is DateStatus.INVALID]
    valid = [p for p in parsed.values() if p.status is DateStatus.VALID]
    assert blanks == [3, 4, 20, 45, 46]
    assert invalid == []
    assert len(valid) == 42
    by_shape = {"iso": 0, "text": 0, "slash": 0}
    for p in valid:
        by_shape["iso" if "-" in p.raw else "slash" if "/" in p.raw else "text"] += 1
    assert by_shape == {"iso": 20, "text": 13, "slash": 9}
    assert parsed[9].value == date(2026, 11, 12)
