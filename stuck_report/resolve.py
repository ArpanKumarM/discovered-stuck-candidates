"""Track B: group rows into applications (DoD §3.2). Contract only; not implemented yet."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from .models import ResolveResult, Row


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
    raise NotImplementedError
