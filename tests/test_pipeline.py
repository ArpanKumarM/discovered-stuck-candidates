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


def test_reordered_columns_give_identical_outcomes_and_messages():
    """The sample with two extra columns, columns fully reversed. Outcomes,
    reasons, accounting and every manager subject/message must be identical.
    The HTML itself may differ (e.g. ignored columns are listed in file order)."""
    import csv
    import io
    from pathlib import Path
    from stuck_report import report

    rows = list(csv.reader(io.StringIO(Path("data/sample.csv").read_text(encoding="utf-8"))))
    rows = [r + ([f"x{i}", f"y{i}"] if i else ["Notes", "Source"]) for i, r in enumerate(rows)]

    def run(table):
        buf = io.StringIO()
        csv.writer(buf).writerows(table)
        ing = ingest.parse_bytes(buf.getvalue().encode())
        s = rules.summarize(ing, resolve.resolve(ing.rows, RD), RD, "s.csv")
        return (vars(s.accounting),
                [(d.application.lines, d.outcome, d.reasons) for d in s.decisions],
                [(report.manager_subject(m, ds, s), report.manager_message(m, ds, s))
                 for m, ds in s.stuck_by_manager().items()])

    normal = run(rows)
    reversed_cols = run([list(reversed(r)) for r in rows])
    assert normal == reversed_cols
    assert normal[0]["stuck"] == 18 and len(normal[2]) == 2
