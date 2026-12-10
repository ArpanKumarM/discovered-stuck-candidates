"""Decide each application's outcome and build the Summary (DoD §3.3-3.5)."""

from __future__ import annotations

from datetime import date

from .dates import DateStatus, parse_date
from .models import (Accounting, Application, CandidateGroup, Decision,
                     IngestResult, Notice, NoticeKind, Outcome, Reason,
                     ResolveResult, Row, Status, Summary, match_status,
                     normalize_email, normalize_text)

#: Stuck when days in status is strictly greater than the limit (DoD §3.4).
LIMITS: dict[Status, int] = {
    Status.ASSESSMENT_COMPLETED: 2,
    Status.INTERVIEW_REQUESTED: 3,
    Status.NEW_CANDIDATE: 7,
    Status.SEND_ASSESSMENT: 7,
    Status.INTERVIEW_SCHEDULED: 7,
    Status.OFFER_SENT: 7,
}

NEXT_ACTIONS: dict[Status, str] = {
    Status.ASSESSMENT_COMPLETED: "Check whether the candidate has been contacted; if not, call to arrange an interview.",
    Status.INTERVIEW_REQUESTED: "Check whether a time was booked; if not, contact the candidate.",
    Status.NEW_CANDIDATE: "Review the application: send the assessment or decline.",
    Status.SEND_ASSESSMENT: "Check the assessment was sent and completed.",
    Status.INTERVIEW_SCHEDULED: "Confirm the interview took place and update the status.",
    Status.OFFER_SENT: "Follow up on the offer.",
}


def reason_text(status_value: str, days: int, limit: int) -> str:
    """Factual reason wording, e.g. 'In Assessment Completed for 19 days (limit 2)'."""
    unit = "day" if days == 1 else "days"
    return f"In {status_value} for {days} {unit} (limit {limit})"


def _name_notice(application: Application) -> list[Notice]:
    """NAME_MISSING when the candidate name is blank (on every row, for a
    conflict, so the notice is never about a guessed row)."""
    rows = application.rows
    if not rows or not rows[0].readable or any(r.name.strip() for r in rows):
        return []
    email = rows[0].email.strip()
    who = f"shown by email {email}" if email else "no email given either"
    return [Notice(NoticeKind.NAME_MISSING,
                   f"Candidate name is missing ({who}).", application.lines)]


_REASON_ORDER = {r: i for i, r in enumerate(Reason)}


def _row_data_reasons(row: Row, report_date: date) -> list[Reason]:
    """Status, manager and date problems of one readable row (precedence steps
    3 and 5). Rejected skips the manager/date checks (step 4 before 5)."""
    reasons: list[Reason] = []
    status = match_status(row.status)
    if status is None:
        reasons.append(Reason.UNKNOWN_STATUS if row.status.strip() else Reason.MISSING_STATUS)
    if status is not Status.REJECTED:
        if not " ".join(row.manager.split()):
            reasons.append(Reason.MISSING_MANAGER)
        parsed = parse_date(row.status_date, report_date)
        if parsed.status is DateStatus.BLANK:
            reasons.append(Reason.MISSING_DATE)
        elif parsed.status is DateStatus.INVALID:
            reasons.append(Reason.INVALID_DATE)
    return reasons


def _ordered(reasons) -> tuple[Reason, ...]:
    return tuple(sorted(set(reasons), key=_REASON_ORDER.__getitem__))


def decide(application: Application, report_date: date) -> Decision:
    """One outcome per application using the DoD §3.3 precedence:
    1 unreadable / no identity -> 2 conflict -> 3 missing or unknown status ->
    4 Rejected -> 5 missing manager / missing or invalid date -> 6 stuck -> 7 on track.
    Review items list every applicable Reason; days_in_status is filled whenever
    the date is valid. Never raises on data.

    Decisions on cases the DoD leaves open:
      * An unreadable row lists only UNREADABLE_ROW (its fields are not known).
      * A conflict lists CONFLICT plus every data problem found in any of its
        rows (each row checked as in steps 3 and 5), so fixing the conflict does
        not hide a blank manager or bad date. The rows disagree, so status, date,
        days and limit stay None and manager stays "". A conflict always has an
        identity, so no identity reason can co-occur.
      * A row without identity is still a single, readable row, so its status,
        manager and date reasons are listed too (AC12 "every reason").
      * Rejected skips the manager/date checks (step 4 before 5), also when the
        row is already in review for a missing identity.
    """
    rows = application.rows
    first = rows[0] if rows else Row(line=0, readable=False)

    if not first.readable:
        return Decision(application, Outcome.NEEDS_REVIEW, (Reason.UNREADABLE_ROW,))

    notices = _name_notice(application)

    if application.conflict:
        found = [Reason.CONFLICT]
        for r in rows:
            found += _row_data_reasons(r, report_date)
        return Decision(application, Outcome.NEEDS_REVIEW, _ordered(found), notices=notices)

    row = first
    reasons: list[Reason] = []
    if application.key is None:
        if not normalize_email(row.email):
            reasons.append(Reason.MISSING_EMAIL)
        if not normalize_text(row.job_title):
            reasons.append(Reason.MISSING_JOB_TITLE)
    reasons += _row_data_reasons(row, report_date)

    status = match_status(row.status)
    manager = " ".join(row.manager.split())
    parsed = parse_date(row.status_date, report_date)
    days = (report_date - parsed.value).days if parsed.status is DateStatus.VALID else None
    limit = LIMITS.get(status) if status is not None else None
    over = days > limit if (days is not None and limit is not None) else None

    decision = Decision(application, Outcome.ON_TRACK, status=status,
                        parsed_date=parsed, days_in_status=days, limit=limit,
                        is_over_limit=over, manager=manager, notices=notices)

    if status is Status.REJECTED and not reasons:
        decision.outcome = Outcome.REJECTED
        return decision

    if reasons:
        decision.outcome = Outcome.NEEDS_REVIEW
        decision.reasons = _ordered(reasons)
        return decision

    if over:
        decision.outcome = Outcome.STUCK
        decision.next_action = NEXT_ACTIONS[status]
    return decision


def candidate_groups(applications: list[Application],
                     decisions: list[Decision]) -> list[CandidateGroup]:
    """Candidates (by email) with applications for 2+ different known job
    titles. One pass, stored once per candidate: linear in the number of
    applications, however many share an email. Sets Decision.group.
    Blank job titles never count as a job, so they can't make a group."""
    by_email: dict[str, list[int]] = {}
    for i, app in enumerate(applications):
        row = app.rows[0]
        email = normalize_email(row.email) if row.readable else ""
        if email:
            by_email.setdefault(email, []).append(i)
    groups: list[CandidateGroup] = []
    for email, idxs in by_email.items():
        known = [i for i in idxs if normalize_text(applications[i].rows[0].job_title)]
        titles = {normalize_text(applications[i].rows[0].job_title) for i in known}
        if len(titles) < 2:
            continue
        name = next((" ".join(r.name.split()) for i in idxs for r in applications[i].rows
                     if r.name.strip()), "")
        for i in idxs:
            decisions[i].group = len(groups)
        groups.append(CandidateGroup(email, name, tuple(known), len(idxs) - len(known)))
    return groups


def summarize(ingest: IngestResult, resolved: ResolveResult,
              report_date: date, source_name: str) -> Summary:
    """Decide every application, group candidates with several jobs (stored
    once), add file-level notices, build Accounting and call Accounting.check()."""
    apps = resolved.applications
    decisions = [decide(app, report_date) for app in apps]
    groups = candidate_groups(apps, decisions)

    notices = list(resolved.notices)
    if ingest.ignored_columns:
        cols = ", ".join(ingest.ignored_columns)
        notices.append(Notice(NoticeKind.UNKNOWN_COLUMNS,
                              f"These columns were not used: {cols}."))
    if ingest.blank_lines > 0:
        n = ingest.blank_lines
        notices.append(Notice(NoticeKind.BLANK_LINES,
                              f"{n} blank line{'' if n == 1 else 's'} skipped."))

    count = {o: sum(d.outcome is o for d in decisions) for o in Outcome}
    accounting = Accounting(
        input_rows=len(ingest.rows),
        duplicates_removed=len(resolved.duplicates),
        rows_in_applications=sum(len(a.rows) for a in apps),
        applications=len(apps),
        stuck=count[Outcome.STUCK],
        on_track=count[Outcome.ON_TRACK],
        rejected=count[Outcome.REJECTED],
        needs_review=count[Outcome.NEEDS_REVIEW],
    )
    accounting.check()

    return Summary(
        source_name=source_name, report_date=report_date, decisions=decisions,
        accounting=accounting, duplicates=list(resolved.duplicates),
        ignored_columns=list(ingest.ignored_columns),
        blank_lines=ingest.blank_lines, notices=notices, empty=ingest.empty,
        candidate_groups=groups)
