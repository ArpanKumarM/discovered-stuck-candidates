"""Cross-module checks: ingest -> resolve -> rules, without the CLI."""

from datetime import date

from stuck_report import ingest, resolve, rules
from stuck_report.models import Outcome, Reason

RD = date(2026, 12, 1)
HEADER = "Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date"
R1 = "Kai Lopez,kai@example.com,Office Assistant,Dana Wu,Interview Scheduled,2026-11-10"


def run(text: str):
    ing = ingest.parse_bytes(text.encode("utf-8"))
    return rules.summarize(ing, resolve.resolve(ing.rows, RD), RD, "t.csv")


def test_line_of_commas_goes_to_needs_review():
    # Regression: a line of commas is a record with every field missing, not a
    # blank line. It must reach Needs review with every missing-field reason.
    s = run("\n".join([HEADER, R1, ",,,,,", ""]))
    assert s.blank_lines == 0
    assert s.accounting.input_rows == 2
    review = s.needs_review()
    assert len(review) == 1
    assert review[0].application.lines == (3,)
    assert review[0].reasons == (Reason.MISSING_EMAIL, Reason.MISSING_JOB_TITLE,
                                 Reason.MISSING_STATUS, Reason.MISSING_MANAGER,
                                 Reason.MISSING_DATE)


def test_two_comma_lines_are_never_merged():
    s = run("\n".join([HEADER, ",,,,,", ",,,,,", ""]))
    assert s.accounting.duplicates_removed == 0
    assert [d.application.lines for d in s.needs_review()] == [(2,), (3,)]


def test_genuinely_blank_lines_are_skipped_and_counted():
    s = run("\n".join([HEADER, "", R1, "   ", ""]))
    assert s.blank_lines == 2
    assert s.accounting.input_rows == 1
    assert [d.outcome for d in s.decisions] == [Outcome.STUCK]
