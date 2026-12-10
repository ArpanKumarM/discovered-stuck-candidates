"""Tests for stuck_report.resolve (DoD §3.2, AC1, AC3, AC10, AC11, AC14a)."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from stuck_report.models import REQUIRED_COLUMNS, NoticeKind, ResolveResult, Row
from stuck_report.resolve import resolve

REPORT_DATE = date(2026, 12, 1)
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample.csv"

BASE = dict(name="Ana Diaz", email="ana@example.com", job_title="Plumber",
            manager="Mike Torres", status="Offer Sent", status_date="2026-11-20")


def row(line: int, **overrides) -> Row:
    return Row(line=line, **{**BASE, **overrides})


def check_invariant(rows: list[Row], result: ResolveResult) -> None:
    placed = [r.line for a in result.applications for r in a.rows]
    removed = [d.line for d in result.duplicates]
    assert sorted(placed + removed) == sorted(r.line for r in rows)
    assert len(set(placed + removed)) == len(rows)
    for app in result.applications:
        assert app.rows, "application without rows"
        assert list(app.lines) == sorted(app.lines)
        assert app.conflict == (len(app.rows) > 1)
        if app.key is None:
            assert len(app.rows) == 1
    firsts = [a.rows[0].line for a in result.applications]
    assert firsts == sorted(firsts)


def run(rows: list[Row]) -> ResolveResult:
    result = resolve(rows, REPORT_DATE)
    check_invariant(rows, result)
    return result


def kinds(result: ResolveResult) -> list[NoticeKind]:
    return [n.kind for n in result.notices]


# ---------------------------------------------------------------------------
# Sample file (AC1, AC3)
# ---------------------------------------------------------------------------

def sample_rows() -> list[Row]:
    with SAMPLE.open(newline="", encoding="utf-8-sig") as fh:
        records = list(csv.DictReader(fh))
    return [
        Row(line=i + 2,
            **{attr: rec[col] for col, attr in REQUIRED_COLUMNS.items()},
            extras={"Assessment Score": rec["Assessment Score"]})
        for i, rec in enumerate(records)
    ]


def test_sample_matches_definition_of_done():
    rows = sample_rows()
    assert len(rows) == 47
    result = run(rows)
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(47, 5)]
    assert len(result.applications) == 44
    assert sum(len(a.rows) for a in result.applications) == 46
    assert [a.lines for a in result.applications if a.conflict] == [(6, 48), (24, 25)]
    assert kinds(result) == [NoticeKind.DUPLICATE_REMOVED]
    assert result.notices[0].lines == (5, 47)
    assert result.duplicates[0].differing == {}


# ---------------------------------------------------------------------------
# Duplicates vs conflicts (AC10, AC14a)
# ---------------------------------------------------------------------------

def test_identical_rows_are_duplicate_without_ignored_warning():
    result = run([row(2), row(3)])
    assert len(result.applications) == 1
    assert not result.applications[0].conflict
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(3, 2)]
    assert kinds(result) == [NoticeKind.DUPLICATE_REMOVED]
    assert "3" in result.notices[0].message and "2" in result.notices[0].message


@pytest.mark.parametrize("other", ["20 Nov 2026", "11/20/2026", "20 nov 2026", " 2026-11-20 "])
def test_equivalent_date_formats_are_duplicates(other):
    result = run([row(2), row(3, status_date=other)])
    assert len(result.duplicates) == 1
    assert not result.applications[0].conflict
    assert result.duplicates[0].differing == {"Status Date": ("2026-11-20", other)}
    assert kinds(result) == [NoticeKind.DUPLICATE_REMOVED, NoticeKind.IGNORED_FIELDS_DIFFER]


def test_score_only_difference_is_duplicate_with_warning():
    rows = [row(2, extras={"Assessment Score": "85"}), row(3, extras={"Assessment Score": "60"})]
    result = run(rows)
    dup = result.duplicates[0]
    assert dup.differing == {"Assessment Score": ("85", "60")}
    assert kinds(result) == [NoticeKind.DUPLICATE_REMOVED, NoticeKind.IGNORED_FIELDS_DIFFER]
    warn = result.notices[1]
    assert warn.lines == (2, 3)
    assert "85" in warn.message and "60" in warn.message and "Assessment Score" in warn.message


def test_unknown_extra_column_differing_is_duplicate():
    rows = [row(2, extras={"Notes": "call back"}), row(3, extras={"Notes": "no answer", "Source": "web"})]
    result = run(rows)
    assert result.duplicates[0].differing == {
        "Notes": ("call back", "no answer"), "Source": ("", "web")}
    assert not result.applications[0].conflict


def test_different_invalid_dates_conflict():
    result = run([row(2, status_date="31/31/2026"), row(3, status_date="99/99/2026")])
    assert result.duplicates == []
    assert result.applications[0].conflict
    assert result.applications[0].lines == (2, 3)


def test_identical_invalid_dates_are_duplicates():
    result = run([row(2, status_date="31/31/2026"), row(3, status_date="31/31/2026")])
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(3, 2)]
    assert not result.applications[0].conflict


def test_valid_vs_blank_date_conflict():
    result = run([row(2), row(3, status_date="")])
    assert result.applications[0].conflict and result.duplicates == []


def test_identical_blank_dates_are_duplicates():
    result = run([row(2, status_date=""), row(3, status_date="  ")])
    assert len(result.duplicates) == 1


def test_future_dates_in_different_formats_conflict():
    # After the report date both are invalid, so they compare by text.
    result = run([row(2, status_date="2026-12-20"), row(3, status_date="12/20/2026")])
    assert result.applications[0].conflict and result.duplicates == []


@pytest.mark.parametrize("field,value", [
    ("name", "  ana   DIAZ "), ("manager", "mike torres"), ("status", "offer  sent"),
])
def test_case_and_spacing_in_compared_fields_is_duplicate(field, value):
    result = run([row(2), row(3, **{field: value})])
    assert len(result.duplicates) == 1
    column = {"name": "Candidate Name", "manager": "Hiring Manager", "status": "Status"}[field]
    assert result.duplicates[0].differing == {column: (BASE[field], value)}


@pytest.mark.parametrize("field,value", [
    ("name", "Ana Diaz-Lopez"), ("manager", "Dana Wu"), ("status", "Rejected"),
    ("status_date", "2026-11-21"), ("status", ""),
])
def test_any_compared_field_difference_is_conflict(field, value):
    result = run([row(2), row(3, **{field: value})])
    assert result.applications[0].conflict and result.duplicates == []
    assert result.notices == []


def test_duplicate_of_conflicting_row_is_still_removed():
    rows = [row(2), row(3, status="Rejected"), row(4, extras={"Assessment Score": "9"})]
    result = run(rows)
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(4, 2)]
    assert len(result.applications) == 1
    assert result.applications[0].conflict
    assert result.applications[0].lines == (2, 3)


def test_duplicate_matches_its_own_variant_in_conflict():
    rows = [row(2), row(3, status="Rejected"), row(4, status="REJECTED")]
    result = run(rows)
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(4, 3)]
    assert result.applications[0].lines == (2, 3)


def test_three_distinct_rows_one_conflict():
    rows = [row(2), row(3, status="Rejected"), row(4, manager="Dana Wu")]
    result = run(rows)
    assert len(result.applications) == 1
    assert result.applications[0].lines == (2, 3, 4)


# ---------------------------------------------------------------------------
# Identity (AC11, AC14)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("field", ["email", "job_title"])
@pytest.mark.parametrize("blank", ["", "   "])
def test_missing_identity_rows_stay_separate(field, blank):
    result = run([row(2, **{field: blank}), row(3, **{field: blank})])
    assert result.duplicates == []
    assert [a.lines for a in result.applications] == [(2,), (3,)]
    assert all(a.key is None and not a.conflict for a in result.applications)
    assert result.notices == []


def test_unreadable_rows_stay_separate():
    bad = [Row(line=2, readable=False, raw_text="a,b"), Row(line=3, readable=False, raw_text="a,b")]
    result = run(bad + [row(4)])
    assert [a.lines for a in result.applications] == [(2,), (3,), (4,)]
    assert [a.key for a in result.applications[:2]] == [None, None]


def test_unreadable_row_with_identity_fields_is_not_compared():
    # Defensive: readable=False always means key None, whatever the fields hold.
    bad = Row(line=3, readable=False, **BASE)
    result = run([row(2), bad])
    assert [a.lines for a in result.applications] == [(2,), (3,)]


def test_email_case_and_outer_spaces_are_same_application():
    result = run([row(2), row(3, email="  ANA@Example.com ", job_title=" plumber ")])
    assert len(result.applications) == 1
    assert result.applications[0].key == ("ana@example.com", "plumber")
    assert len(result.duplicates) == 1


def test_email_inner_spaces_are_different_application():
    result = run([row(2), row(3, email="ana @example.com")])
    assert [a.lines for a in result.applications] == [(2,), (3,)]
    assert result.duplicates == []


def test_job_title_inner_spaces_are_same_application():
    result = run([row(2), row(3, job_title="Plumber ", status="Rejected"), row(4, job_title="Senior  Plumber")])
    assert [a.lines for a in result.applications] == [(2, 3), (4,)]
    assert result.applications[0].conflict


def test_same_candidate_different_jobs_are_separate():
    result = run([row(2), row(3, job_title="Electrician")])
    assert len(result.applications) == 2 and result.duplicates == []


# ---------------------------------------------------------------------------
# Ordering and robustness
# ---------------------------------------------------------------------------

def test_applications_ordered_by_first_row_line():
    rows = [
        row(2, email="b@x.com"),
        row(3, email=""),
        row(4, email="a@x.com"),
        row(5, email="b@x.com", status="Rejected"),
        Row(line=6, readable=False),
        row(7, email="a@x.com"),
    ]
    result = run(rows)
    assert [a.lines for a in result.applications] == [(2, 5), (3,), (4,), (6,)]
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(7, 4)]


def test_unsorted_input_is_resolved_in_line_order():
    result = run([row(5, status="Rejected"), row(3), row(9)])
    assert result.applications[0].lines == (3, 5)
    assert [(d.line, d.kept_line) for d in result.duplicates] == [(9, 3)]


def test_empty_input():
    result = run([])
    assert result.applications == [] and result.duplicates == [] and result.notices == []


def test_odd_values_never_raise():
    rows = [row(2, status_date="\x00"), row(3, name="éé", status_date="0000-00-00"),
            row(4, status_date="2026-1-5"), row(5, status_date="1/5/2026")]
    result = run(rows)
    assert len(result.applications) == 1
