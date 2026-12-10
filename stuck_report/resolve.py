"""Group rows into applications (DoD §3.2)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from .dates import parse_date
from .models import (
    Application,
    AppKey,
    DuplicateRemoved,
    Notice,
    NoticeKind,
    ResolveResult,
    Row,
    normalize_text,
)

#: Compared text fields: Row attribute -> column name shown to the user.
_TEXT_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "Candidate Name"),
    ("manager", "Hiring Manager"),
    ("status", "Status"),
)
_DATE_COLUMN = "Status Date"


def _signature(row: Row, report_date: date) -> tuple:
    """Everything that decides whether two same-key rows are equivalent."""
    return (
        *(normalize_text(getattr(row, attr)) for attr, _ in _TEXT_FIELDS),
        parse_date(row.status_date, report_date).comparison_key,
    )


def _differing(kept: Row, removed: Row) -> dict[str, tuple[str, str]]:
    """Raw values that differ between two equivalent rows (kept, removed).

    Covers compared fields written differently (case, spacing, date format)
    and every extra column. A column missing from one row counts as ""."""
    diff: dict[str, tuple[str, str]] = {}
    for attr, column in _TEXT_FIELDS:
        a, b = getattr(kept, attr), getattr(removed, attr)
        if a != b:
            diff[column] = (a, b)
    if kept.status_date != removed.status_date:
        diff[_DATE_COLUMN] = (kept.status_date, removed.status_date)
    for column in dict.fromkeys([*kept.extras, *removed.extras]):
        a, b = kept.extras.get(column, ""), removed.extras.get(column, "")
        if a != b:
            diff[column] = (a, b)
    return diff


def _describe(diff: dict[str, tuple[str, str]]) -> str:
    return "; ".join(f'{col}: "{a}" vs "{b}"' for col, (a, b) in diff.items())


def resolve(rows: Sequence[Row], report_date: date) -> ResolveResult:
    """Group rows by Row.key into Applications.

      * Rows with key None (unreadable, blank Email or Job Title) each become
        their own Application and are never compared with any other row.
      * Two rows with the same key are DUPLICATES when name, manager and status
        are equal by models.normalize_text, and their dates are equal by
        dates.parse_date(raw, report_date).comparison_key. Scores and extras are
        ignored. Keep the first in file order; record DuplicateRemoved with any
        differing ignored fields, plus matching Notices.
      * Otherwise they CONFLICT: one Application with all distinct rows, conflict=True.
        No winner is chosen.
      * Every input row ends up in exactly one Application.rows or in duplicates.
    Never raises on data.
    """
    ordered = sorted(rows, key=lambda r: r.line)  # stable: file order

    applications: list[Application] = []
    by_key: dict[AppKey, Application] = {}
    kept_by_sig: dict[AppKey, dict[tuple, Row]] = {}
    duplicates: list[DuplicateRemoved] = []
    notices: list[Notice] = []

    for row in ordered:
        key = row.key
        if key is None:
            applications.append(Application(key=None, rows=[row]))
            continue

        sig = _signature(row, report_date)
        app = by_key.get(key)
        if app is None:
            app = Application(key=key, rows=[row])
            by_key[key] = app
            kept_by_sig[key] = {sig: row}
            applications.append(app)
            continue

        kept = kept_by_sig[key].get(sig)
        if kept is None:
            kept_by_sig[key][sig] = row
            app.rows.append(row)
            app.conflict = True
            continue

        diff = _differing(kept, row)
        duplicates.append(DuplicateRemoved(line=row.line, kept_line=kept.line, differing=diff))
        notices.append(Notice(
            NoticeKind.DUPLICATE_REMOVED,
            f"Line {row.line} repeats line {kept.line} and was removed as a duplicate.",
            (kept.line, row.line),
        ))
        if diff:
            notices.append(Notice(
                NoticeKind.IGNORED_FIELDS_DIFFER,
                f"Line {row.line} was treated as a duplicate of line {kept.line}, "
                f"although these values differ (line {kept.line} vs line {row.line}): "
                f"{_describe(diff)}.",
                (kept.line, row.line),
            ))

    applications.sort(key=lambda a: a.rows[0].line)  # already in order; kept explicit
    return ResolveResult(applications=applications, duplicates=duplicates, notices=notices)
