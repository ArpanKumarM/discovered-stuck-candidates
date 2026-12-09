from datetime import date

import pytest

import expected_sample
from stuck_report import cli, ingest, report, resolve, rules
from stuck_report.dates import parse_date
from stuck_report.models import (
    Accounting, Application, Decision, Outcome, Reason, Row, Status, Summary,
    application_key, match_status, normalize_email, normalize_header, normalize_text,
)


# --- normalization --------------------------------------------------------

def test_normalize_text():
    assert normalize_text("  Dana   Wu ") == "dana wu"
    assert normalize_text("") == ""


@pytest.mark.parametrize("raw", ["Status Date", " status date ", "STATUS  DATE", "﻿Status Date"])
def test_normalize_header(raw):
    assert normalize_header(raw) == "status date"


@pytest.mark.parametrize("raw, expected", [
    ("New candidate", Status.NEW_CANDIDATE),
    ("New Candidate", Status.NEW_CANDIDATE),
    ("  interview   requested ", Status.INTERVIEW_REQUESTED),
    ("REJECTED", Status.REJECTED),
    ("", None),
    ("Hired", None),
    ("Interview", None),
])
def test_match_status(raw, expected):
    assert match_status(raw) is expected


def test_all_seven_statuses_known():
    assert len(Status) == 7


def test_application_key_normalizes_email_and_job():
    assert application_key(" Kai.Lopez@Example.com ", "office assistant") == \
        application_key("kai.lopez@example.com", "Office Assistant ")


def test_email_is_trimmed_and_lowercased_only():
    assert normalize_email("  Kai.Lopez@Example.COM ") == "kai.lopez@example.com"
    # inner spaces are not collapsed: these stay different identities
    assert application_key("kai lopez@example.com", "Plumber") != \
        application_key("kai  lopez@example.com", "Plumber")


def test_job_title_inner_spaces_collapse():
    assert application_key("a@x.com", "HVAC  Technician") == application_key("a@x.com", "hvac technician")


@pytest.mark.parametrize("email, job", [("", "Plumber"), ("a@b.c", ""), ("  ", "Plumber"), ("", "")])
def test_missing_identity_gives_no_key(email, job):
    assert application_key(email, job) is None


def test_row_key():
    assert Row(line=2, email="A@x.com", job_title="Plumber").key == ("a@x.com", "plumber")
    assert Row(line=2, email="", job_title="Plumber").key is None
    # unreadable rows never have identity, whatever their fields say
    assert Row(line=2, email="a@x.com", job_title="Plumber", readable=False).key is None


def test_rows_with_same_fields_but_different_lines_are_distinct():
    assert Row(line=2, email="a@x.com") != Row(line=3, email="a@x.com")


def test_extras_do_not_affect_row_equality():
    assert Row(line=2, extras={"Score": "1"}) == Row(line=2, extras={"Score": "2"})


# --- accounting -----------------------------------------------------------

def sample_accounting(**overrides):
    values = dict(expected_sample.ACCOUNTING)   # DoD AC1
    values.update(overrides)
    return Accounting(**values)


def test_accounting_check_passes_for_dod_sample_numbers():
    sample_accounting().check()


def test_accounting_detects_lost_row():
    with pytest.raises(AssertionError, match="rows"):
        sample_accounting(rows_in_applications=45).check()


def test_accounting_detects_outcome_mismatch():
    with pytest.raises(AssertionError, match="applications"):
        sample_accounting(stuck=17).check()


# --- summary helpers ------------------------------------------------------

def _decision(line, outcome, manager="", days=None, reasons=()):
    app = Application(key=(f"e{line}", "j"), rows=[Row(line=line)])
    return Decision(application=app, outcome=outcome, manager=manager,
                    days_in_status=days, reasons=tuple(reasons))


def _summary(decisions):
    return Summary(source_name="x.csv", report_date=date(2026, 12, 1), decisions=decisions,
                   accounting=sample_accounting(), duplicates=[], ignored_columns=[],
                   blank_lines=0, notices=[])


def test_stuck_by_manager_groups_case_insensitively_and_sorts_by_days():
    s = _summary([
        _decision(2, Outcome.STUCK, "Dana Wu", 3),
        _decision(3, Outcome.STUCK, "dana wu ", 10),
        _decision(4, Outcome.STUCK, "Mike Torres", 5),
        _decision(5, Outcome.ON_TRACK, "Dana Wu", 1),
        _decision(6, Outcome.NEEDS_REVIEW, "", 20, [Reason.MISSING_MANAGER]),
    ])
    groups = s.stuck_by_manager()
    assert list(groups) == ["Dana Wu", "Mike Torres"]          # first spelling seen
    assert [d.application.lines for d in groups["Dana Wu"]] == [(3,), (2,)]
    assert [d.application.lines for d in groups["Mike Torres"]] == [(4,)]


def test_needs_review_lists_conflicts_first_then_file_order():
    s = _summary([
        _decision(9, Outcome.NEEDS_REVIEW, reasons=[Reason.MISSING_DATE]),
        _decision(3, Outcome.NEEDS_REVIEW, reasons=[Reason.MISSING_MANAGER]),
        _decision(7, Outcome.NEEDS_REVIEW, reasons=[Reason.CONFLICT]),
        _decision(4, Outcome.STUCK, "Dana Wu", 9),
    ])
    assert [d.application.lines for d in s.needs_review()] == [(7,), (3,), (9,)]


# --- contracts are frozen but not yet implemented -------------------------

def test_rules_tables_cover_every_active_status():
    active = set(Status) - {Status.REJECTED}
    assert set(rules.LIMITS) == active
    assert set(rules.NEXT_ACTIONS) == active
    assert rules.LIMITS[Status.ASSESSMENT_COMPLETED] == 2
    assert rules.LIMITS[Status.INTERVIEW_REQUESTED] == 3
    assert {rules.LIMITS[s] for s in active - {Status.ASSESSMENT_COMPLETED, Status.INTERVIEW_REQUESTED}} == {7}


def test_reason_text_is_factual():
    assert rules.reason_text("Assessment Completed", 19, 2) == "In Assessment Completed for 19 days (limit 2)"
    assert rules.reason_text("Offer Sent", 1, 7) == "In Offer Sent for 1 day (limit 7)"


def test_esc_escapes_markup():
    assert report.esc('<script>alert("1")</script>') == "&lt;script&gt;alert(&quot;1&quot;)&lt;/script&gt;"


@pytest.mark.parametrize("call", [
    lambda: ingest.parse_bytes(b""),
    lambda: resolve.resolve([], date(2026, 12, 1)),
    lambda: rules.decide(Application(key=None, rows=[Row(line=2)]), date(2026, 12, 1)),
    lambda: report.render(_summary([])),
    lambda: cli.main([]),
])
def test_stubs_not_implemented_yet(call):
    # Remove each case as its track lands.
    with pytest.raises(NotImplementedError):
        call()


def test_parse_date_used_by_contract_is_importable():
    assert parse_date("2026-11-12").value == date(2026, 11, 12)
