"""Track C: decide each application's outcome (DoD §3.3-3.5). Contract only;
the limits and wording below are fixed by the DoD and can be used now."""

from __future__ import annotations

from datetime import date

from .models import (Application, Decision, IngestResult, ResolveResult,
                     Status, Summary)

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


def decide(application: Application, report_date: date) -> Decision:
    """One outcome per application using the DoD §3.3 precedence:
    1 unreadable / no identity -> 2 conflict -> 3 missing or unknown status ->
    4 Rejected -> 5 missing manager / missing or invalid date -> 6 stuck -> 7 on track.
    Review items list every applicable Reason; days_in_status is filled whenever
    the date is valid. Never raises on data."""
    raise NotImplementedError


def summarize(ingest: IngestResult, resolved: ResolveResult,
              report_date: date, source_name: str) -> Summary:
    """Decide every application, add OTHER_APPLICATIONS and NAME_MISSING notices,
    build Accounting and call Accounting.check() before returning."""
    raise NotImplementedError
