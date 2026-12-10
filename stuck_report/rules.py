"""Decide each application's outcome and build the Summary (DoD §3.3-3.5)."""

from __future__ import annotations

from datetime import date

from .dates import DateStatus, parse_date
from .models import (Accounting, Application, Decision, IngestResult, Notice,
                     NoticeKind, Outcome, Reason, ResolveResult, Row, Status,
                     Summary, match_status, normalize_email, normalize_text)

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


def decide(application: Application, report_date: date) -> Decision:
    """One outcome per application using the DoD §3.3 precedence:
    1 unreadable / no identity -> 2 conflict -> 3 missing or unknown status ->
    4 Rejected -> 5 missing manager / missing or invalid date -> 6 stuck -> 7 on track.
    Review items list every applicable Reason; days_in_status is filled whenever
    the date is valid. Never raises on data.

    Decisions on cases the DoD leaves open:
      * An unreadable row lists only UNREADABLE_ROW (its fields are not known).
      * A conflict lists CONFLICT only: its rows disagree, so per-row fields are
        not evaluated (status, date, days, limit stay None; manager stays "").
        A conflict always has an identity, so no identity reason can co-occur.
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
        return Decision(application, Outcome.NEEDS_REVIEW, (Reason.CONFLICT,),
                        notices=notices)

    row = first
    reasons: list[Reason] = []
    if application.key is None:
        if not normalize_email(row.email):
            reasons.append(Reason.MISSING_EMAIL)
        if not normalize_text(row.job_title):
            reasons.append(Reason.MISSING_JOB_TITLE)

    status = match_status(row.status)
    if status is None:
        reasons.append(Reason.UNKNOWN_STATUS if row.status.strip() else Reason.MISSING_STATUS)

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

    if status is not Status.REJECTED:
        if not manager:
            reasons.append(Reason.MISSING_MANAGER)
        if parsed.status is DateStatus.BLANK:
            reasons.append(Reason.MISSING_DATE)
        elif parsed.status is DateStatus.INVALID:
            reasons.append(Reason.INVALID_DATE)

    if reasons:
        decision.outcome = Outcome.NEEDS_REVIEW
        decision.reasons = tuple(sorted(reasons, key=list(Reason).index))
        return decision

    if over:
        decision.outcome = Outcome.STUCK
        decision.next_action = NEXT_ACTIONS[status]
    return decision


def _emails(application: Application) -> set[str]:
    return {normalize_email(r.email) for r in application.rows
            if r.readable and normalize_email(r.email)}


def _job_title(application: Application) -> str:
    title = " ".join(application.rows[0].job_title.split()) if application.rows else ""
    return title or "(no job title)"


def _who(application: Application) -> str:
    """Candidate as shown on the office-manager page: name, else email."""
    row = application.rows[0]
    return " ".join(row.name.split()) or row.email.strip() or "(no name or email)"


def _line_label(lines: tuple[int, ...]) -> str:
    return ("line " if len(lines) == 1 else "lines ") + ", ".join(map(str, lines))


def summarize(ingest: IngestResult, resolved: ResolveResult,
              report_date: date, source_name: str) -> Summary:
    """Decide every application, add OTHER_APPLICATIONS and NAME_MISSING notices,
    build Accounting and call Accounting.check() before returning."""
    apps = resolved.applications
    decisions = [decide(app, report_date) for app in apps]

    by_email: dict[str, list[int]] = {}
    for i, app in enumerate(apps):
        for e in _emails(app):
            by_email.setdefault(e, []).append(i)
    for i, (app, d) in enumerate(zip(apps, decisions)):
        others = sorted({j for e in _emails(app) for j in by_email[e] if j != i})
        if others:
            # Self-contained message: the report also lists these notes away
            # from the candidate, so name the candidate, job and line here.
            titles = ", ".join(f"{_job_title(apps[j])} ({_line_label(apps[j].lines)})"
                               for j in others)
            lines = tuple(sorted(ln for j in others for ln in apps[j].lines))
            d.notices.append(Notice(
                NoticeKind.OTHER_APPLICATIONS,
                f"{_who(app)} ({_job_title(app)}, {_line_label(app.lines)}) "
                f"also applied for: {titles}.", lines))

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
        blank_lines=ingest.blank_lines, notices=notices, empty=ingest.empty)
