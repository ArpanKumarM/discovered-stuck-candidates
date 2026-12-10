"""Track C: outcomes per application and the Summary (DoD §3.3-3.5, AC1-AC9, AC12).

Applications are built by hand so these tests do not depend on ingest/resolve.
"""

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

import expected_sample
from stuck_report.dates import DateStatus
from stuck_report.models import (REQUIRED_COLUMNS, Application, DuplicateRemoved,
                                 IngestResult, Notice, NoticeKind, Outcome, Reason,
                                 ResolveResult, Row, Status, application_key)
from stuck_report.rules import LIMITS, NEXT_ACTIONS, decide, summarize

RD = date(2026, 12, 1)
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample.csv"


def ago(days: int) -> str:
    return (RD - timedelta(days=days)).isoformat()


def row(line=2, **kw) -> Row:
    fields = dict(name="Ana Kim", email="ana@example.com", job_title="Plumber",
                  manager="Dana Wu", status="Offer Sent", status_date=ago(1))
    fields.update(kw)
    return Row(line=line, **fields)


def app(*rows: Row, conflict=False) -> Application:
    return Application(key=rows[0].key, rows=list(rows), conflict=conflict)


def d(**kw):
    return decide(app(row(**kw)), RD)


# --- precedence 1: unreadable / no identity --------------------------------

def test_unreadable_row_lists_only_unreadable():
    r = Row(line=5, readable=False, raw_text="a,b")
    dec = decide(Application(key=None, rows=[r]), RD)
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.UNREADABLE_ROW,)
    assert dec.notices == [] and dec.days_in_status is None


def test_missing_email():
    dec = d(email="  ")
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.MISSING_EMAIL,)
    assert dec.days_in_status == 1 and dec.limit == 7 and dec.is_over_limit is False


def test_missing_job_title():
    dec = d(job_title="")
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.MISSING_JOB_TITLE,)


def test_missing_identity_lists_every_other_reason():
    dec = d(email="", job_title="", status="Hired", manager="", status_date="")
    assert dec.reasons == (Reason.MISSING_EMAIL, Reason.MISSING_JOB_TITLE,
                           Reason.UNKNOWN_STATUS, Reason.MISSING_MANAGER,
                           Reason.MISSING_DATE)


def test_missing_identity_beats_rejected():
    dec = d(email="", status="Rejected", manager="")
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.MISSING_EMAIL,)   # Rejected skips manager/date


# --- precedence 2: conflict -------------------------------------------------

def test_conflict_lists_every_data_problem_of_its_rows_and_no_row_fields():
    a = app(row(line=6, status="Interview Scheduled", manager=""),
            row(line=48, status="New candidate", status_date="bad"), conflict=True)
    dec = decide(a, RD)
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.CONFLICT, Reason.MISSING_MANAGER, Reason.INVALID_DATE)
    assert dec.status is None and dec.parsed_date is None
    assert dec.days_in_status is None and dec.is_over_limit is None
    assert dec.manager == ""


def test_conflict_without_other_problems_lists_only_conflict():
    a = app(row(line=2, status="Offer Sent"), row(line=3, status="New candidate"), conflict=True)
    assert decide(a, RD).reasons == (Reason.CONFLICT,)


def test_conflict_hidden_problems_regression():
    # Codex repro: row A has no manager and an impossible date; row B has an
    # unknown status and no date. Every problem must be listed, once each.
    a = app(row(line=2, manager="", status_date="impossible"),
            row(line=3, status="Hired", status_date=""), conflict=True)
    assert decide(a, RD).reasons == (Reason.CONFLICT, Reason.UNKNOWN_STATUS,
                                     Reason.MISSING_MANAGER, Reason.MISSING_DATE,
                                     Reason.INVALID_DATE)


def test_conflict_rejected_row_skips_manager_and_date_checks():
    a = app(row(line=2, status="Rejected", manager="", status_date=""),
            row(line=3, status="Offer Sent"), conflict=True)
    assert decide(a, RD).reasons == (Reason.CONFLICT,)


def test_conflict_beats_rejected():
    a = app(row(line=2, status="Rejected"), row(line=3, status="Offer Sent"), conflict=True)
    assert decide(a, RD).outcome is Outcome.NEEDS_REVIEW


# --- precedence 3: status ---------------------------------------------------

def test_missing_status():
    dec = d(status="   ")
    assert dec.outcome is Outcome.NEEDS_REVIEW and dec.reasons == (Reason.MISSING_STATUS,)
    assert dec.status is None and dec.limit is None and dec.is_over_limit is None
    assert dec.days_in_status == 1


def test_unknown_status_hired():
    dec = d(status="Hired", status_date=ago(100))
    assert dec.reasons == (Reason.UNKNOWN_STATUS,)
    assert dec.days_in_status == 100 and dec.is_over_limit is None


def test_ac12_unknown_status_no_manager_no_date_one_item_three_reasons():
    dec = d(status="Hired", manager="", status_date="")
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.UNKNOWN_STATUS, Reason.MISSING_MANAGER, Reason.MISSING_DATE)
    assert dec.days_in_status is None and dec.parsed_date.status is DateStatus.BLANK


@pytest.mark.parametrize("raw", ["offer sent", "OFFER SENT", "  Offer   Sent ", "oFfEr sEnT"])
def test_status_case_and_space_variants_accepted(raw):
    dec = d(status=raw, status_date=ago(8))
    assert dec.status is Status.OFFER_SENT and dec.outcome is Outcome.STUCK


# --- precedence 4: rejected -------------------------------------------------

def test_rejected_counted_only():
    dec = d(status="Rejected", status_date=ago(100))
    assert dec.outcome is Outcome.REJECTED and dec.reasons == ()
    assert dec.next_action is None and dec.limit is None


@pytest.mark.parametrize("kw", [dict(manager=""), dict(status_date=""),
                                dict(status_date="99/99/2026"),
                                dict(manager="", status_date="")])
def test_rejected_with_missing_fields_still_rejected(kw):
    dec = d(status="rejected", **kw)
    assert dec.outcome is Outcome.REJECTED and dec.reasons == ()


# --- precedence 5: manager and date ----------------------------------------

def test_missing_manager_keeps_days_and_over_limit():
    dec = d(manager=" ", status="Assessment Completed", status_date=ago(10))
    assert dec.outcome is Outcome.NEEDS_REVIEW
    assert dec.reasons == (Reason.MISSING_MANAGER,)
    assert dec.days_in_status == 10 and dec.limit == 2 and dec.is_over_limit is True
    assert dec.next_action is None and dec.manager == ""


def test_missing_date():
    dec = d(status_date="")
    assert dec.reasons == (Reason.MISSING_DATE,)
    assert dec.days_in_status is None and dec.is_over_limit is None and dec.limit == 7


@pytest.mark.parametrize("raw", ["13/01/2026", "2026-02-30", "yesterday", "2026-12-02"])
def test_invalid_date_including_future(raw):
    dec = d(status_date=raw)
    assert dec.reasons == (Reason.INVALID_DATE,)
    assert dec.parsed_date.status is DateStatus.INVALID and dec.days_in_status is None


def test_missing_manager_and_invalid_date():
    dec = d(manager="", status_date="2027-01-01")
    assert dec.reasons == (Reason.MISSING_MANAGER, Reason.INVALID_DATE)


# --- precedence 6/7: stuck and on track ------------------------------------

@pytest.mark.parametrize("status, limit", [(s, n) for s, n in LIMITS.items()])
def test_ac9_limit_boundaries(status, limit):
    at = d(status=status.value, status_date=ago(limit))
    assert at.outcome is Outcome.ON_TRACK and at.is_over_limit is False
    assert at.days_in_status == limit and at.next_action is None
    over = d(status=status.value, status_date=ago(limit + 1))
    assert over.outcome is Outcome.STUCK and over.is_over_limit is True
    assert over.days_in_status == limit + 1 and over.limit == limit
    assert over.next_action == NEXT_ACTIONS[status]


def test_stuck_fields_and_manager_display():
    dec = d(manager="  Dana   Wu ", status="Interview Requested", status_date="11/12/2026")
    assert dec.outcome is Outcome.STUCK
    assert dec.manager == "Dana Wu"
    assert dec.parsed_date.value == date(2026, 11, 12) and dec.days_in_status == 19


def test_same_day_is_zero_days_on_track():
    dec = d(status_date=RD.isoformat())
    assert dec.days_in_status == 0 and dec.outcome is Outcome.ON_TRACK


@pytest.mark.parametrize("extras", [{}, {"Assessment Score": "0"},
                                    {"Assessment Score": "100", "Other": "x"}])
@pytest.mark.parametrize("days, outcome", [(2, Outcome.ON_TRACK), (3, Outcome.STUCK)])
def test_scores_never_matter(extras, days, outcome):
    r = Row(line=2, name="A", email="a@x.com", job_title="J", manager="M",
            status="Assessment Completed", status_date=ago(days), extras=extras)
    assert decide(app(r), RD).outcome is outcome


@pytest.mark.parametrize("days, outcome", [(8, Outcome.STUCK), (1, Outcome.ON_TRACK)])
def test_blank_name_keeps_outcome_with_notice(days, outcome):
    dec = d(name="  ", email="ana@example.com", status_date=ago(days))
    assert dec.outcome is outcome
    assert [n.kind for n in dec.notices] == [NoticeKind.NAME_MISSING]
    assert "ana@example.com" in dec.notices[0].message
    assert dec.notices[0].lines == (2,)


def test_named_row_has_no_notice():
    assert d().notices == []


# --- summarize ---------------------------------------------------------------

def ingest_of(rows, **kw):
    return IngestResult(rows=list(rows), columns=list(REQUIRED_COLUMNS), ignored_columns=[], **kw)


def test_summarize_counts_and_file_notices():
    r1 = row(line=2, status_date=ago(10))                    # stuck
    r2 = row(line=3, email="b@x.com", status_date=ago(1))    # on track
    r3 = row(line=4, email="c@x.com", status="Rejected")     # rejected
    r4 = row(line=5, email="d@x.com", manager="")            # review
    r5 = row(line=6, status_date=ago(10))                    # duplicate of r1
    dup_notice = Notice(NoticeKind.DUPLICATE_REMOVED, "Line 6 duplicates line 2.", (6,))
    resolved = ResolveResult([app(r1), app(r2), app(r3), app(r4)],
                             [DuplicateRemoved(6, 2)], [dup_notice])
    ing = IngestResult(rows=[r1, r2, r3, r4, r5], columns=[], ignored_columns=["X", "Y"],
                       blank_lines=2)
    s = summarize(ing, resolved, RD, "f.csv")
    a = s.accounting
    assert (a.input_rows, a.duplicates_removed, a.rows_in_applications, a.applications) == (5, 1, 4, 4)
    assert (a.stuck, a.on_track, a.rejected, a.needs_review) == (1, 1, 1, 1)
    assert [n.kind for n in s.notices] == [NoticeKind.DUPLICATE_REMOVED,
                                           NoticeKind.UNKNOWN_COLUMNS, NoticeKind.BLANK_LINES]
    assert "X, Y" in s.notices[1].message and "2 blank lines" in s.notices[2].message
    assert s.source_name == "f.csv" and s.report_date == RD and not s.empty
    assert s.ignored_columns == ["X", "Y"] and s.blank_lines == 2
    assert s.duplicates == [DuplicateRemoved(6, 2)]


def test_summarize_no_file_notices_when_clean():
    r = row()
    s = summarize(ingest_of([r]), ResolveResult([app(r)], []), RD, "f.csv")
    assert s.notices == []


def test_candidate_groups_stored_once():
    a1 = row(line=2, email="Lena@Example.com", job_title="Plumber")
    a2 = row(line=3, email=" lena@example.com ", job_title="Electrician")
    a3 = row(line=4, email="lena@example.com", job_title="")        # no identity, same email
    b = row(line=5, email="other@example.com")
    apps = [app(a1), app(a2), app(a3), app(b)]
    s = summarize(ingest_of([a1, a2, a3, b]), ResolveResult(apps, []), RD, "f.csv")
    assert len(s.candidate_groups) == 1
    g = s.candidate_groups[0]
    assert g.email == "lena@example.com" and g.name == a1.name
    assert g.decision_indexes == (0, 1)          # known job titles only
    assert g.unknown_job_records == 1
    assert [dec.group for dec in s.decisions] == [0, 0, 0, None]
    # nothing repeated per application, and outcomes are not changed
    assert all(not dec.notices for dec in s.decisions)
    assert s.decisions[0].outcome is Outcome.ON_TRACK


def test_unknown_job_titles_never_make_a_multi_job_group():
    # Codex repro: the same email twice with a blank job title
    r1, r2 = row(line=2, job_title=""), row(line=3, job_title="  ")
    s = summarize(ingest_of([r1, r2]), ResolveResult([app(r1), app(r2)], []), RD, "f.csv")
    assert s.candidate_groups == []
    # one known title plus unknown ones is still only one known job
    r3 = row(line=4, job_title="Plumber")
    s = summarize(ingest_of([r1, r2, r3]),
                  ResolveResult([app(r1), app(r2), app(r3)], []), RD, "f.csv")
    assert s.candidate_groups == []


def test_same_job_title_spelled_differently_is_one_job():
    r1 = row(line=2, job_title="Plumber")
    r2 = row(line=3, job_title="  plumber ", email="other@example.com")
    r3 = row(line=4, job_title="PLUMBER")       # same email as r1, normalizes to same title
    s = summarize(ingest_of([r1, r2, r3]),
                  ResolveResult([app(r1), app(r2), app(r3)], []), RD, "f.csv")
    assert s.candidate_groups == []


def test_candidate_groups_scale_linearly_with_shared_email():
    # 12,000 applications from one email: the shared information is stored
    # once (one group), not copied onto every application (12,000^2).
    rows = [row(line=i + 2, job_title=f"Job {i}") for i in range(12_000)]
    s = summarize(ingest_of(rows), ResolveResult([app(r) for r in rows], []), RD, "f.csv")
    assert len(s.candidate_groups) == 1
    assert len(s.candidate_groups[0].decision_indexes) == 12_000
    assert all(not dec.notices for dec in s.decisions)


def test_accounting_check_is_called():
    r1, r2 = row(line=2), row(line=3, email="b@x.com")
    # r2 is neither in an application nor a duplicate: a bug the check must catch
    with pytest.raises(AssertionError):
        summarize(ingest_of([r1, r2]), ResolveResult([app(r1)], []), RD, "f.csv")


def test_summary_for_empty_ingest():
    s = summarize(ingest_of([], empty=True), ResolveResult([], []), RD, "empty.csv")
    assert s.empty and s.decisions == [] and s.notices == []
    a = s.accounting
    assert (a.input_rows, a.applications, a.stuck, a.needs_review) == (0, 0, 0, 0)


# --- sample file (AC1, AC3-AC7) ---------------------------------------------

def sample_rows() -> list[Row]:
    with SAMPLE.open(newline="", encoding="utf-8-sig") as f:
        rows = []
        for i, rec in enumerate(csv.DictReader(f)):
            fields = {attr: rec[col] for col, attr in REQUIRED_COLUMNS.items()}
            rows.append(Row(line=i + 2, extras={"Assessment Score": rec["Assessment Score"]},
                            **fields))
    return rows


def sample_summary():
    rows = sample_rows()
    by_line = {r.line: r for r in rows}
    conflicts = {6: 48, 24: 25}
    skip = {47, 48, 25}
    apps = []
    for r in rows:
        if r.line in skip:
            continue
        if r.line in conflicts:
            apps.append(Application(r.key, [r, by_line[conflicts[r.line]]], conflict=True))
        else:
            apps.append(Application(application_key(r.email, r.job_title), [r]))
    resolved = ResolveResult(apps, [DuplicateRemoved(47, 5)])
    ing = IngestResult(rows=rows, columns=list(REQUIRED_COLUMNS) + ["Assessment Score"],
                       ignored_columns=[])
    return summarize(ing, resolved, expected_sample.REPORT_DATE, "sample.csv")


def lines_with(s, outcome):
    return sorted(dec.application.lines[0] for dec in s.decisions if dec.outcome is outcome)


def test_sample_matches_expected():
    s = sample_summary()
    a = s.accounting
    assert vars(a) == expected_sample.ACCOUNTING
    groups = s.stuck_by_manager()
    assert {m: sorted(dec.application.lines[0] for dec in ds) for m, ds in groups.items()} \
        == expected_sample.STUCK_BY_MANAGER
    for ds in groups.values():   # longest in status first
        days = [dec.days_in_status for dec in ds]
        assert days == sorted(days, reverse=True)
    assert lines_with(s, Outcome.REJECTED) == expected_sample.REJECTED_LINES
    assert lines_with(s, Outcome.ON_TRACK) == expected_sample.ON_TRACK_LINES

    review = s.needs_review()
    assert [dec.application.lines for dec in review if Reason.CONFLICT in dec.reasons] == \
        [tuple(p) for p in expected_sample.CONFLICT_LINES]
    assert sorted(dec.application.lines[0] for dec in review
                  if Reason.MISSING_MANAGER in dec.reasons) == expected_sample.MISSING_MANAGER_LINES
    assert sorted(dec.application.lines[0] for dec in review
                  if Reason.MISSING_DATE in dec.reasons) == expected_sample.BLANK_DATE_LINES
    line45 = next(dec for dec in review if dec.application.lines == (45,))
    assert line45.reasons == (Reason.MISSING_MANAGER, Reason.MISSING_DATE)

    plain = [dec for dec in review if Reason.CONFLICT not in dec.reasons]
    assert dict(yes=sum(dec.is_over_limit is True for dec in plain),
                no=sum(dec.is_over_limit is False for dec in plain),
                not_evaluable=sum(dec.is_over_limit is None for dec in plain)) == \
        expected_sample.REVIEW_OVER_LIMIT


def test_sample_other_applications_page_only():
    s = sample_summary()
    flagged = {g.email: len(g.decision_indexes) for g in s.candidate_groups}
    assert flagged == expected_sample.MULTI_JOB_CANDIDATES
    assert all(g.unknown_job_records == 0 for g in s.candidate_groups)
    # no blank names in the sample
    assert all(n.kind is not NoticeKind.NAME_MISSING
               for dec in s.decisions for n in dec.notices)
