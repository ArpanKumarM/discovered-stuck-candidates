"""HTML report rendering. Summaries are built by hand."""

from __future__ import annotations

import html
import re
from datetime import date

import pytest

from stuck_report import report, rules
from stuck_report.dates import parse_date
from stuck_report.models import (Accounting, Application, Decision,
                                 DuplicateRemoved, Notice, NoticeKind, Outcome,
                                 Reason, Row, Status, Summary, application_key)

XSS = "<script>alert(1)</script>"
REPORT_DATE = date(2026, 12, 1)


# --- builders --------------------------------------------------------------

def row(line, name="Ann Fox", email="ann@example.com", job="Plumber", manager="Dana Wu",
        status="Assessment Completed", status_date="2026-11-12", **kw):
    return Row(line=line, name=name, email=email, job_title=job, manager=manager,
               status=status, status_date=status_date, **kw)


def app(*rows, conflict=False):
    r = rows[0]
    return Application(key=r.key, rows=list(rows), conflict=conflict)


def stuck(r, days, status=Status.ASSESSMENT_COMPLETED, limit=2, notices=()):
    return Decision(application=app(r), outcome=Outcome.STUCK, status=status,
                    parsed_date=parse_date(r.status_date), days_in_status=days, limit=limit,
                    is_over_limit=True, next_action=rules.NEXT_ACTIONS[status],
                    manager=r.manager, notices=list(notices))


def review(a, *reasons, days=None, notices=()):
    return Decision(application=a, outcome=Outcome.NEEDS_REVIEW, reasons=tuple(reasons),
                    days_in_status=days, manager=a.row.manager, notices=list(notices))


def summary(decisions, notices=(), duplicates=(), ignored=(), blank=0, empty=False,
            source="export.csv"):
    count = {o: sum(d.outcome is o for d in decisions) for o in Outcome}
    rows = sum(len(d.application.rows) for d in decisions)
    acc = Accounting(input_rows=rows + len(duplicates), duplicates_removed=len(duplicates),
                     rows_in_applications=rows, applications=len(decisions),
                     stuck=count[Outcome.STUCK], on_track=count[Outcome.ON_TRACK],
                     rejected=count[Outcome.REJECTED], needs_review=count[Outcome.NEEDS_REVIEW])
    acc.check()
    return Summary(source_name=source, report_date=REPORT_DATE, decisions=list(decisions),
                   accounting=acc, duplicates=list(duplicates), ignored_columns=list(ignored),
                   blank_lines=blank, notices=list(notices), empty=empty)


def messages(page: str) -> dict[str, str]:
    """Manager heading -> unescaped plain text of that manager's textarea."""
    out = {}
    for m in re.finditer(r'<article class="message" id="message-\d+">.*?<h3>To: (.*?)</h3>'
                         r'.*?<textarea[^>]*>(.*?)</textarea>', page, re.S):
        out[html.unescape(m.group(1))] = html.unescape(m.group(2))
    return out


def subjects(page: str) -> dict[str, str]:
    """Manager heading -> unescaped subject line."""
    out = {}
    for m in re.finditer(r'<article class="message" id="message-\d+">.*?<h3>To: (.*?)</h3>'
                         r'.*?<input id="subj-\d+" type="text" readonly value="(.*?)">', page, re.S):
        out[html.unescape(m.group(1))] = html.unescape(m.group(2))
    return out


def section(page: str, sid: str) -> str:
    m = re.search(rf'<section id="{sid}"[^>]*>(.*?)</section>', page, re.S)
    assert m, sid
    return m.group(1)


# --- escaping (AC17) -------------------------------------------------------

def test_csv_values_are_escaped_everywhere():
    r = row(2, name=XSS, manager=XSS, job=XSS)
    bad = row(3, manager="", job=XSS, name=XSS)
    s = summary(
        [stuck(r, 19), review(app(bad), Reason.MISSING_MANAGER, days=4),
         review(app(Row(line=4, readable=False, raw_text=XSS + ",x")), Reason.UNREADABLE_ROW)],
        notices=[Notice(NoticeKind.UNKNOWN_COLUMNS,
                        f"These columns are not used by the report and were ignored: {XSS}.")],
        ignored=[XSS], source=XSS + ".csv")
    page = report.render(s)
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    # The only real script element is the copy helper.
    assert page.count("<script>") == 1
    # Textarea content is escaped but the copied text is the original value.
    msgs = messages(page)
    assert XSS in msgs  # manager heading unescapes to the raw name
    assert XSS in msgs[XSS]


def test_ignored_columns_shown_even_without_notice():
    page = report.render(summary([stuck(row(2), 5)], ignored=["Favourite Colour"], blank=2))
    details = section(page, "details")
    assert "Favourite Colour" in details
    assert "2 blank lines skipped" in details


# --- message privacy (AC18, AC7) -------------------------------------------

def test_manager_messages_only_contain_their_own_candidates():
    other = Notice(NoticeKind.OTHER_APPLICATIONS,
                   "ann@example.com also applied for Electrician and Plumber.", (2, 3))
    a = row(2, job="Plumber", manager="Dana Wu")
    b = row(3, job="Electrician", manager="Mike Torres", status="Interview Requested")
    c = row(4, name="Bo Li", email="bo@example.com", job="Roofer", manager="Dana Wu")
    rev = row(5, name="Cy Ng", email="cy@example.com", job="Painter", manager="")
    s = summary([
        stuck(a, 19, notices=[other]),
        stuck(b, 6, status=Status.INTERVIEW_REQUESTED, limit=3, notices=[other]),
        stuck(c, 4),
        review(app(rev), Reason.MISSING_MANAGER, days=3),
    ])
    page = report.render(s)
    msgs = messages(page)
    assert set(msgs) == {"Dana Wu", "Mike Torres"}
    dana, mike = msgs["Dana Wu"], msgs["Mike Torres"]
    assert "Plumber" in dana and "Bo Li" in dana
    assert "Electrician" not in dana and "Mike" not in dana and "Torres" not in dana
    assert "Plumber" not in mike and "Bo Li" not in mike
    assert "Dana" not in mike and "Wu" not in mike
    for text in (dana, mike):
        assert "also applied" not in text
        assert "Cy Ng" not in text and "Painter" not in text
    subj = subjects(page)
    assert subj["Dana Wu"] == "Hiring follow-up: 2 candidates past the status limit (as of 2026-12-01)"
    assert subj["Mike Torres"] == "Hiring follow-up: 1 candidate past the status limit (as of 2026-12-01)"
    # ... but the office manager sees the candidate's jobs grouped on the page.
    notes = section(page, "notes")
    assert "1 candidate applied for more than one job" in notes
    assert "Plumber (line 2, stuck, in Dana Wu&#x27;s message)" in notes
    assert "Electrician (line 3, stuck, in Mike Torres&#x27;s message)" in notes


def test_name_missing_shows_email_in_message():
    r = row(2, name="  ", email="nona@example.com")
    note = Notice(NoticeKind.NAME_MISSING, "Candidate name is blank; shown by email.", (2,))
    page = report.render(summary([stuck(r, 9, notices=[note])]))
    text = messages(page)["Dana Wu"]
    assert "nona@example.com (name missing)" in text
    assert "Candidate name is blank; shown by email." in text


def test_message_uses_factual_wording_and_next_action():
    s = summary([stuck(row(2), 19), stuck(row(3, email="x@example.com", name="Al B"), 1,
                                          status=Status.OFFER_SENT, limit=7)])
    page = report.render(s)
    text = messages(page)["Dana Wu"]
    assert "In Assessment Completed for 19 days (limit 2)" in text
    assert "In Offer Sent for 1 day (limit 7)" in text
    assert rules.NEXT_ACTIONS[Status.ASSESSMENT_COMPLETED] in text
    assert text.index("Ann Fox") < text.index("Al B")  # longest first
    low = page.lower()
    for phrase in ("nobody called", "never booked", "no one called", "was not called"):
        assert phrase not in low


def test_copy_button_and_readonly_textarea():
    page = report.render(summary([stuck(row(2), 5)]))
    assert re.search(r'<textarea id="msg-1" readonly', page)
    assert "copyMessage('msg-1')" in page
    assert "navigator.clipboard" in page and "execCommand('copy')" in page


# --- needs review ----------------------------------------------------------

def test_conflicts_listed_first_with_all_rows():
    r6 = row(6, name="Rosa Lopez", email="rosa@example.com", job="Plumber", status="Interview Requested",
             status_date="2026-11-20")
    r48 = row(48, name="Rosa Lopez", email="rosa@example.com", job="Plumber", manager="Mike Torres",
              status="Offer Sent", status_date="21 Nov 2026")
    missing = review(app(row(3, manager="")), Reason.MISSING_MANAGER, days=19)
    conflict = review(app(r6, r48, conflict=True), Reason.CONFLICT)
    page = report.render(summary([missing, conflict]))
    rev = section(page, "needs-review")
    first, second = rev.index('id="review-1"'), rev.index('id="review-2"')
    block1 = rev[first:second]
    assert "Lines 6 and 48" in block1
    for value in ("Interview Requested", "Offer Sent", "Dana Wu", "Mike Torres",
                  "2026-11-20", "21 Nov 2026", "rosa@example.com"):
        assert value in block1
    assert "Decide which record is correct and fix the other in Discovered" in block1
    block2 = rev[second:]
    assert "Line 3" in block2 and "Add the hiring manager in Discovered" in block2
    assert "19 days" in block2


def test_every_reason_has_problem_and_fix():
    assert set(report.REASON_TEXT) == set(Reason)
    decisions = [review(app(row(i + 2, email=f"e{i}@example.com")), reason)
                 for i, reason in enumerate(Reason)]
    page = report.render(summary(decisions))
    for reason in Reason:
        problem, fix = report.REASON_TEXT[reason]
        assert problem and fix
        assert html.escape(fix) in page


def test_unreadable_row_shows_raw_text_and_line():
    bad = Row(line=7, readable=False, raw_text="Ann,ann@x.com,Plumber")
    page = report.render(summary([review(app(bad), Reason.UNREADABLE_ROW)]))
    rev = section(page, "needs-review")
    assert "Line 7" in rev and "Ann,ann@x.com,Plumber" in rev


def test_review_item_lists_every_reason_and_unknown_days():
    r = row(45, manager="", status_date="")
    page = report.render(summary([review(app(r), Reason.MISSING_MANAGER, Reason.MISSING_DATE)]))
    rev = section(page, "needs-review")
    assert report.REASON_TEXT[Reason.MISSING_MANAGER][1] in rev
    assert report.REASON_TEXT[Reason.MISSING_DATE][1] in rev
    assert "Days in status: unknown" in rev


# --- summary, accounting, empty --------------------------------------------

def test_header_shows_report_date_and_source():
    page = report.render(summary([stuck(row(2), 5)], source="weekly_export.csv"))
    head = page[:page.index("</header>")]
    assert "2026-12-01" in head and "weekly_export.csv" in head


def test_accounting_numbers_and_file_notices():
    decisions = [stuck(row(2), 5), stuck(row(3, email="b@x.com"), 9),
                 Decision(application=app(row(4, email="c@x.com")), outcome=Outcome.ON_TRACK),
                 Decision(application=app(row(5, email="d@x.com")), outcome=Outcome.REJECTED),
                 review(app(row(6, email="e@x.com", manager="")), Reason.MISSING_MANAGER)]
    dup = DuplicateRemoved(line=7, kept_line=2)
    notices = [Notice(NoticeKind.DUPLICATE_REMOVED, "Line 7 repeats line 2 and was removed.", (7, 2)),
               Notice(NoticeKind.IGNORED_FIELDS_DIFFER, "Assessment Score differs: 80 vs 90.", (7, 2))]
    page = report.render(summary(decisions, notices=notices, duplicates=[dup]))
    acc = section(page, "accounting")
    assert "6 rows = 1 duplicate removed + 5 rows in applications" in acc
    assert "5 applications = 2 stuck + 1 on track + 1 rejected + 1 needs review" in acc
    assert "does NOT add up" not in acc
    summ = section(page, "summary")
    for card, n in (("stuck", 2), ("review", 1), ("ok", 1), ("rejected", 1)):
        assert re.search(rf'class="card {card}"[^>]*><span class="num">{n}</span>', summ), card
    assert "6 rows read &middot; 1 duplicate removed &middot; 5 applications &middot; every row accounted for" in summ
    details = section(page, "details")
    assert "Line 7 repeats line 2" in details and "Assessment Score differs: 80 vs 90." in details
    # Section order (DoD §3.6): messages come before the review items.
    order = [page.index(f'<section id="{s}"') for s in ("summary", "messages", "needs-review",
                                                         "details", "accounting")]
    assert order == sorted(order)


def test_empty_summary_page():
    s = summary([], empty=True, source="empty.csv")
    page = report.render(s)
    assert "This export contains no applicants." in page
    assert "2026-12-01" in page and "empty.csv" in page
    assert "<textarea" not in page
    assert page.startswith("<!DOCTYPE html>") and page.rstrip().endswith("</html>")


def test_no_stuck_candidates_means_no_messages():
    d = Decision(application=app(row(2)), outcome=Outcome.ON_TRACK)
    page = report.render(summary([d]))
    assert "<textarea" not in page
    assert "Nothing needs review." in page


# --- self-contained and deterministic (AC20) --------------------------------

def test_no_external_resources():
    page = report.render(summary([stuck(row(2), 5)], ignored=["X"]))
    assert "http://" not in page and "https://" not in page
    assert not re.search(r"<(link|img|iframe)\b", page)
    assert not re.search(r"\bsrc\s*=", page)


def test_render_is_deterministic():
    def build():
        other = Notice(NoticeKind.OTHER_APPLICATIONS, "Also applied for Roofer.", (2, 9))
        return summary([stuck(row(2), 19, notices=[other]), stuck(row(3, email="z@x.com",
                        manager="Mike Torres"), 4),
                        review(app(row(4, email="q@x.com", manager="")), Reason.MISSING_MANAGER)],
                       ignored=["Notes"], blank=1)
    assert report.render(build()) == report.render(build())


@pytest.mark.parametrize("status", [s for s in Status if s is not Status.REJECTED])
def test_every_active_status_renders_a_reason(status):
    limit = rules.LIMITS[status]
    page = report.render(summary([stuck(row(2, status=status.value), limit + 1,
                                        status=status, limit=limit)]))
    assert rules.reason_text(status.value, limit + 1, limit) in messages(page)["Dana Wu"]


def test_application_key_helper_used_in_builders():
    # Guard: the hand-built rows really have identities (so they are realistic).
    assert row(2).key == application_key("ann@example.com", "Plumber")


# --- usability features (presentation only) ----------------------------------

def test_header_nav_links_to_messages_and_review():
    s = summary([stuck(row(2), 5), review(app(row(3, email="q@x.com", manager="")), Reason.MISSING_MANAGER)])
    head = report.render(s).split("</header>")[0]
    assert 'href="#messages">Messages <span class="pill">1</span>' in head
    assert 'href="#needs-review">Needs review <span class="pill">1</span>' in head


def test_copy_buttons_for_subject_and_message():
    page = report.render(summary([stuck(row(2), 5)]))
    assert "copyMessage('subj-1')" in page and 'data-label="Copy subject"' in page
    assert 'class="btn primary" data-target="msg-1"' in page and 'data-label="Copy message"' in page
    assert 'id="status-msg-1"' in page and 'aria-live="polite"' in page


def test_common_issue_all_applications_for_a_job_lack_a_manager():
    decisions = [review(app(row(i, email=f"e{i}@x.com", job="Electrician", manager="")),
                        Reason.MISSING_MANAGER, days=3) for i in range(2, 5)]
    decisions.append(stuck(row(9, email="z@x.com", job="Plumber"), 5))
    page = report.render(summary(decisions))
    rev = section(page, "needs-review")
    assert "No hiring manager on all 3 Electrician applications in this export" in rev
    assert "Add the hiring manager for these Electrician applications in Discovered." in rev


def test_common_issue_does_not_claim_all_when_some_have_a_manager():
    decisions = [review(app(row(i, email=f"e{i}@x.com", job="Electrician", manager="")),
                        Reason.MISSING_MANAGER) for i in range(2, 4)]
    decisions.append(stuck(row(9, email="z@x.com", job="Electrician"), 5))
    rev = section(report.render(summary(decisions)), "needs-review")
    assert "No hiring manager on 2 Electrician applications" in rev and "all 2" not in rev


def test_unknown_status_asks_to_verify_not_change():
    decisions = [review(app(row(i, email=f"h{i}@x.com", status="Hired")), Reason.UNKNOWN_STATUS)
                 for i in (2, 3)]
    rev = section(report.render(summary(decisions)), "needs-review")
    assert "change it to one of the standard statuses" not in rev
    assert "no need to change it" in rev
    assert "let us know whether the report should recognise it" in rev
    assert "2 records have the status &quot;Hired&quot;" in rev
    assert "Unrecognised status: &quot;Hired&quot;" in rev


def test_review_items_are_expandable_and_filterable_with_conflicts_open():
    r6 = row(6, email="r@x.com", status="Offer Sent")
    r7 = row(7, email="r@x.com", status="New candidate")
    other = review(app(row(3, email="m@x.com", manager="", status_date="")),
                   Reason.MISSING_MANAGER, Reason.MISSING_DATE)
    rev = section(report.render(summary([review(app(r6, r7, conflict=True), Reason.CONFLICT), other])),
                  "needs-review")
    assert re.search(r'<details class="item conflict" id="review-1" data-reasons="conflict" open>', rev)
    assert re.search(r'<details class="item" id="review-2" data-reasons="missing_manager missing_date">', rev)
    assert "filterReview('missing_manager')" in rev and "No hiring manager (1)" in rev
    assert "All (2)" in rev


def test_notes_section_absent_when_nothing_to_note():
    assert '<section id="notes">' not in report.render(summary([stuck(row(2), 5)]))


def test_see_how_link_opens_row_accounting():
    page = report.render(summary([stuck(row(2), 5)]))
    assert '<a href="#accounting" onclick="openAccounting()">see how</a>' in page
    assert "function openAccounting()" in page
    assert re.search(r'<section id="accounting">\s*<details class="fold">', page)
