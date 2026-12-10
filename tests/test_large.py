"""AC19: a generated 12,000-row file with independently known expected counts.

The generator (tests/make_large.py) never imports the tool; the expected
counts come from its plan. The pipeline test skips until ingest, resolve and
rules are implemented, then activates automatically.
"""

from __future__ import annotations

import csv
import io
import re
import time
from collections import Counter
from datetime import date

import pytest

import make_large

REPORT_DATE = date(2026, 12, 1)


@pytest.fixture(scope="module")
def generated():
    return make_large.generate(report_date=REPORT_DATE)


def _records(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


# ---------------------------------------------------------------------------
# Generator self-tests (no dependency on the tool)
# ---------------------------------------------------------------------------

def test_at_least_12000_rows(generated):
    data, expected = generated
    records = _records(data)
    assert len(records) >= 12_000
    assert len(records) == expected.input_rows


def test_crlf_and_valid_csv(generated):
    data, _ = generated
    assert data.startswith(b"Email,Candidate Name,Status,Job Title,Status Date,")
    assert b"\r\n" in data
    width = {len(r) for r in csv.reader(io.StringIO(data.decode("utf-8"), newline=""))}
    assert width == {len(make_large.HEADER)}


def test_deterministic():
    a, ea = make_large.generate(seed=7)
    b, eb = make_large.generate(seed=7)
    c, _ = make_large.generate(seed=8)
    assert a == b and ea == eb
    assert a != c


def test_expected_is_consistent(generated):
    _, e = generated
    assert e.input_rows == e.duplicates_removed + e.rows_in_applications
    assert e.applications == e.stuck + e.on_track + e.rejected + e.needs_review
    assert sum(e.stuck_by_manager.values()) == e.stuck
    assert e.review_reason_counts["CONFLICT"] == e.conflicts
    # Every review item has at least one reason, so reasons >= items.
    assert sum(e.review_reason_counts.values()) >= e.needs_review
    for name in ("MISSING_EMAIL", "MISSING_JOB_TITLE", "CONFLICT", "MISSING_STATUS",
                 "UNKNOWN_STATUS", "MISSING_MANAGER", "MISSING_DATE", "INVALID_DATE"):
        assert e.review_reason_counts.get(name, 0) > 0, name
    assert e.duplicates_removed > 0 and e.conflicts > 0


def test_content_mix(generated):
    data, e = generated
    records = _records(data)
    managers = {" ".join(r["Hiring Manager"].split()).casefold()
                for r in records if r["Hiring Manager"].strip()}
    assert len(managers) >= 5
    assert len(e.stuck_by_manager) >= 5
    # Case/space variants of a manager are present...
    assert any(r["Hiring Manager"] == " dana wu " for r in records)
    # ...but the canonical spelling of every manager appears first.
    first_seen: dict[str, str] = {}
    for r in records:
        if r["Hiring Manager"].strip():
            first_seen.setdefault(" ".join(r["Hiring Manager"].split()).casefold(),
                                  r["Hiring Manager"])
    assert set(first_seen.values()) == set(make_large.MANAGERS)

    dates = [r["Status Date"] for r in records]
    assert any(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in dates)
    assert any(re.fullmatch(r"\d{1,2} [A-Z][a-z]{2} \d{4}", d) for d in dates)
    assert any(re.fullmatch(r"\d{2}/\d{2}/\d{4}", d) for d in dates)
    assert "" in dates and "13/45/2026" in dates and "2026-02-30" in dates

    statuses = Counter(r["Status"] for r in records)
    assert statuses[""] > 0 and statuses["Hired"] > 0 and statuses["On Hold"] > 0
    assert statuses["Rejected"] > 0
    assert any(r["Email"] == "" for r in records)
    assert any(r["Job Title"] == "" for r in records)
    assert any(r["Candidate Name"] == "" for r in records)
    assert len({r["Source"] for r in records}) > 3
    assert len({r["Assessment Score"] for r in records}) > 50


# ---------------------------------------------------------------------------
# The real pipeline against the expected counts
# ---------------------------------------------------------------------------

def test_pipeline_matches_expected(generated):
    from stuck_report import ingest, resolve, rules
    from stuck_report.models import Outcome

    data, e = generated
    try:
        start = time.perf_counter()
        ing = ingest.parse_bytes(data)
        res = resolve.resolve(ing.rows, REPORT_DATE)
        summary = rules.summarize(ing, res, REPORT_DATE, "large.csv")
        elapsed = time.perf_counter() - start
    except NotImplementedError as exc:
        pytest.skip(f"pipeline not implemented yet ({exc!r}); AC19 check activates once "
                    "ingest.parse_bytes, resolve.resolve and rules.summarize exist")

    a = summary.accounting
    assert {
        "input_rows": a.input_rows,
        "duplicates_removed": a.duplicates_removed,
        "rows_in_applications": a.rows_in_applications,
        "applications": a.applications,
        "stuck": a.stuck,
        "on_track": a.on_track,
        "rejected": a.rejected,
        "needs_review": a.needs_review,
    } == {
        "input_rows": e.input_rows,
        "duplicates_removed": e.duplicates_removed,
        "rows_in_applications": e.rows_in_applications,
        "applications": e.applications,
        "stuck": e.stuck,
        "on_track": e.on_track,
        "rejected": e.rejected,
        "needs_review": e.needs_review,
    }

    by_manager = {m: len(ds) for m, ds in summary.stuck_by_manager().items()}
    assert by_manager == e.stuck_by_manager

    reasons: Counter = Counter()
    for d in summary.decisions:
        if d.outcome is Outcome.NEEDS_REVIEW:
            reasons.update(r.name.upper() for r in d.reasons)
    assert dict(reasons) == e.review_reason_counts

    conflicts = sum(1 for d in summary.decisions if d.application.conflict)
    assert conflicts == e.conflicts

    assert elapsed < 10, f"pipeline took {elapsed:.1f}s (AC19 limit 10s)"
