"""Render the self-contained HTML page (DoD §3.6).

The page is for a non-technical office manager. In order it shows:
  1. a summary (counts and file-level warnings),
  2. Needs review (conflicts first; line numbers, the problem, what to fix),
  3. one copyable plain-text message per hiring manager,
  4. the row accounting.

Every CSV-derived value goes through esc(). The output depends only on the
Summary, so the same Summary always renders to byte-identical HTML.
"""

from __future__ import annotations

import html

from .models import (MANAGER_VISIBLE_NOTICES, Decision, Notice, NoticeKind,
                     Reason, Row, Summary)
from .rules import LIMITS, NEXT_ACTIONS, reason_text


#: Identifies a file as one of our reports. The CLI only ever overwrites or
#: removes an existing output file that contains this marker.
REPORT_MARKER = '<meta name="generator" content="stuck_report">'


def esc(value: object) -> str:
    """The single escaping helper. Every CSV-derived value goes through it."""
    return html.escape(str(value), quote=True)


#: Reason -> (the problem in plain English, what to fix). Covers every Reason.
REASON_TEXT: dict[Reason, tuple[str, str]] = {
    Reason.UNREADABLE_ROW: (
        "This line could not be read: it has the wrong number of fields.",
        "Check this record in Discovered and export again; the line is shown as it appears in the file."),
    Reason.MISSING_EMAIL: (
        "The email address is blank, so this record cannot be matched to other records.",
        "Add the candidate's email address in Discovered."),
    Reason.MISSING_JOB_TITLE: (
        "The job title is blank, so this record cannot be matched to other records.",
        "Add the job title in Discovered."),
    Reason.CONFLICT: (
        "The same candidate and job appear more than once with different details.",
        "Decide which record is correct and fix the other in Discovered."),
    Reason.MISSING_STATUS: (
        "The status is blank.",
        "Set the candidate's current status in Discovered."),
    Reason.UNKNOWN_STATUS: (
        "The status is not one this report recognises.",
        "Check the status in Discovered and change it to one of the standard statuses."),
    Reason.MISSING_MANAGER: (
        "No hiring manager is listed.",
        "Add the hiring manager in Discovered."),
    Reason.MISSING_DATE: (
        "The status date is blank, so days in status cannot be counted.",
        "Add the date the candidate entered this status in Discovered."),
    Reason.INVALID_DATE: (
        "The status date could not be read as a date (or is after the report date).",
        "Correct the status date in Discovered (for example 2026-11-12)."),
}

_FILE_NOTICE_TITLES: dict[NoticeKind, str] = {
    NoticeKind.DUPLICATE_REMOVED: "Duplicate removed",
    NoticeKind.IGNORED_FIELDS_DIFFER: "Duplicate with different ignored values",
    NoticeKind.UNKNOWN_COLUMNS: "Columns ignored",
    NoticeKind.BLANK_LINES: "Blank lines skipped",
    NoticeKind.NAME_MISSING: "Candidate name missing",
    NoticeKind.OTHER_APPLICATIONS: "Also applied for other jobs",
}

_CSS = """
body{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;color:#222;max-width:960px;margin:2em auto;padding:0 1em;line-height:1.45}
h1{margin-bottom:.2em}h2{border-bottom:2px solid #ddd;padding-bottom:.2em;margin-top:2em}
.meta{color:#555;margin-top:0}
table{border-collapse:collapse;margin:.5em 0 1em}
th,td{border:1px solid #ccc;padding:.3em .6em;text-align:left;vertical-align:top}
th{background:#f3f3f3}
td.num{text-align:right}
.item{border:1px solid #ddd;border-left:4px solid #c77;padding:.6em 1em;margin:.8em 0;break-inside:avoid}
.item.conflict{border-left-color:#c33}
.fix{font-weight:bold}
.note{color:#555}
.raw{font-family:monospace;white-space:pre-wrap;background:#f7f7f7;padding:.2em .4em}
.message{border:1px solid #ddd;padding:.6em 1em;margin:1em 0;break-inside:avoid}
.message textarea{width:100%;box-sizing:border-box;font-family:inherit;font-size:.95em}
.copy{margin-top:.3em}
.ok{color:#262}.bad{color:#a22}
@media print{.copy{display:none}textarea{border:none;resize:none;overflow:visible}body{margin:0}}
""".strip()

_SCRIPT = """
function copyMessage(id){
  var t=document.getElementById(id);
  var b=document.querySelector('[data-target="'+id+'"]');
  function done(){if(b){b.textContent='Copied';setTimeout(function(){b.textContent='Copy';},1500);}}
  function fallback(){t.focus();t.select();try{document.execCommand('copy');done();}catch(e){}}
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t.value).then(done,fallback);}
  else{fallback();}
}
""".strip()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _lines_text(lines: tuple[int, ...] | list[int]) -> str:
    lines = list(lines)
    if not lines:
        return ""
    if len(lines) == 1:
        return f"line {lines[0]}"
    return "lines " + ", ".join(str(n) for n in lines[:-1]) + f" and {lines[-1]}"


def _display_name(row: Row) -> str:
    """Candidate name, or the email with 'name missing' when the name is blank."""
    name = " ".join(row.name.split())
    if name:
        return name
    email = row.email.strip()
    return f"{email} (name missing)" if email else "(name and email missing)"


def _status_value(d: Decision) -> str:
    return d.status.value if d.status is not None else " ".join(d.application.row.status.split())


def _limit(d: Decision) -> int | None:
    if d.limit is not None:
        return d.limit
    return LIMITS.get(d.status) if d.status is not None else None


def _stuck_reason(d: Decision) -> str:
    limit = _limit(d)
    if d.days_in_status is not None and limit is not None:
        return reason_text(_status_value(d), d.days_in_status, limit)
    return f"In {_status_value(d)}"


def _next_action(d: Decision) -> str:
    if d.next_action:
        return d.next_action
    return NEXT_ACTIONS.get(d.status, "") if d.status is not None else ""


def _days_text(d: Decision) -> str:
    """Days in status for a review item, where known."""
    if d.days_in_status is None:
        return "Days in status: unknown."
    unit = "day" if d.days_in_status == 1 else "days"
    text = f"Days in status: {d.days_in_status} {unit}"
    limit = _limit(d)
    if limit is not None:
        over = d.is_over_limit if d.is_over_limit is not None else d.days_in_status > limit
        text += f" (limit {limit}; {'over' if over else 'within'} the limit)"
    return text + "."


# ---------------------------------------------------------------------------
# Manager messages (plain text; only that manager's stuck applications)
# ---------------------------------------------------------------------------

def manager_message(manager: str, decisions: list[Decision], summary: Summary) -> str:
    """Plain-text message for one manager. Contains only the given (stuck)
    decisions and only notices whose kind is in MANAGER_VISIBLE_NOTICES."""
    first = manager.split()[0] if manager.split() else manager
    count = _plural(len(decisions), "candidate")
    out = [
        f"Hi {first},",
        "",
        f"As of {summary.report_date.isoformat()}, {count} in your hiring "
        f"{'has' if len(decisions) == 1 else 'have'} been in the same status longer than the limit:",
        "",
    ]
    for i, d in enumerate(decisions, 1):
        row = d.application.row
        out.append(f"{i}. {_display_name(row)} - {' '.join(row.job_title.split())}")
        out.append(f"   {_stuck_reason(d)}")
        action = _next_action(d)
        if action:
            out.append(f"   Suggested next action: {action}")
        for n in d.notices:
            if n.kind in MANAGER_VISIBLE_NOTICES:
                out.append(f"   Note: {n.message}")
        out.append("")
    out.append("Could you take a look and update Discovered? Thank you.")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Page sections
# ---------------------------------------------------------------------------

def _header(summary: Summary) -> list[str]:
    a = summary.accounting
    return [
        "<header>",
        "<h1>Stuck candidates report</h1>",
        f'<p class="meta">Report date: <strong>{esc(summary.report_date.isoformat())}</strong>'
        f' &middot; Source file: <strong>{esc(summary.source_name)}</strong>'
        f' &middot; {esc(_plural(a.input_rows, "row"))} read, '
        f'{esc(_plural(a.applications, "application"))}</p>',
        "</header>",
    ]


def _file_notices(summary: Summary) -> list[Notice]:
    """File-level notices, plus fallbacks for facts the notices don't cover."""
    notices = list(summary.notices)
    kinds = {n.kind for n in notices}
    if summary.duplicates and NoticeKind.DUPLICATE_REMOVED not in kinds:
        for dup in summary.duplicates:
            notices.append(Notice(NoticeKind.DUPLICATE_REMOVED,
                                  f"Line {dup.line} is a duplicate of line {dup.kept_line} and was removed.",
                                  (dup.line, dup.kept_line)))
    if summary.ignored_columns and NoticeKind.UNKNOWN_COLUMNS not in kinds:
        notices.append(Notice(NoticeKind.UNKNOWN_COLUMNS,
                              "These columns are not used by the report and were ignored: "
                              + ", ".join(summary.ignored_columns) + "."))
    if summary.blank_lines and NoticeKind.BLANK_LINES not in kinds:
        notices.append(Notice(NoticeKind.BLANK_LINES,
                              f"{_plural(summary.blank_lines, 'blank line')} skipped."))
    return notices


def _candidate_notices(summary: Summary) -> list[Notice]:
    """Per-application notices for the office-manager page (deduplicated, file order)."""
    seen: set[tuple[NoticeKind, str, tuple[int, ...]]] = set()
    out: list[Notice] = []
    for d in summary.decisions:
        for n in d.notices:
            key = (n.kind, n.message, n.lines)
            if key not in seen:
                seen.add(key)
                out.append(n)
    return out


def _notice_li(n: Notice) -> str:
    where = f" ({esc(_lines_text(n.lines))})" if n.lines else ""
    title = _FILE_NOTICE_TITLES.get(n.kind, "Note")
    return f"<li><strong>{esc(title)}:</strong> {esc(n.message)}{where}</li>"


def _summary_section(summary: Summary) -> list[str]:
    a = summary.accounting
    managers = summary.stuck_by_manager()
    out = [
        '<section id="summary">',
        "<h2>Summary</h2>",
        "<ul>",
        f"<li><strong>{esc(_plural(a.stuck, 'application'))} stuck</strong>"
        f" across {esc(_plural(len(managers), 'hiring manager'))}; a message for each manager is below.</li>",
        f"<li><strong>{esc(_plural(a.needs_review, 'record'))} need your review</strong> before they can be checked.</li>",
        f"<li>{esc(_plural(a.on_track, 'application'))} on track (no action needed).</li>",
        f"<li>{esc(_plural(a.rejected, 'application'))} rejected (counted only, not messaged).</li>",
        f"<li>{esc(_plural(a.duplicates_removed, 'duplicate row'))} removed.</li>",
        f"<li>{esc(_plural(a.input_rows, 'row'))} read from the file.</li>",
        "</ul>",
    ]
    file_notices = _file_notices(summary)
    if file_notices:
        out += ["<h3>About the file</h3>", "<ul>"]
        out += [_notice_li(n) for n in file_notices]
        out.append("</ul>")
    cand = _candidate_notices(summary)
    if cand:
        out += ["<h3>Notes about candidates (for you only, not in the messages)</h3>", "<ul>"]
        out += [_notice_li(n) for n in cand]
        out.append("</ul>")
    out.append("</section>")
    return out


_ROW_HEADERS = ("Line", "Candidate Name", "Email", "Job Title", "Hiring Manager", "Status", "Status Date")


def _rows_table(rows: list[Row]) -> list[str]:
    out = ["<table>", "<tr>" + "".join(f"<th>{esc(h)}</th>" for h in _ROW_HEADERS) + "</tr>"]
    for r in rows:
        if not r.readable:
            out.append(f'<tr><td class="num">{esc(r.line)}</td>'
                       f'<td colspan="6"><span class="raw">{esc(r.raw_text)}</span></td></tr>')
            continue
        cells = (r.line, r.name, r.email, r.job_title, r.manager, r.status, r.status_date)
        tds = [f'<td class="num">{esc(r.line)}</td>']
        tds += [f"<td>{esc(c)}</td>" if c.strip() else "<td><em>(blank)</em></td>" for c in cells[1:]]
        out.append("<tr>" + "".join(tds) + "</tr>")
    out.append("</table>")
    return out


def _review_item(i: int, d: Decision) -> list[str]:
    app = d.application
    conflict = Reason.CONFLICT in d.reasons
    r0 = app.row
    title = _lines_text(app.lines).capitalize()
    if conflict:
        who = " ".join(r0.name.split()) or r0.email.strip()
        title += f": {who} / {' '.join(r0.job_title.split())}"
    elif r0.readable:
        title += f": {_display_name(r0)} / {' '.join(r0.job_title.split()) or '(no job title)'}"
    out = [f'<div class="item{" conflict" if conflict else ""}" id="review-{i}">',
           f"<h3>{esc(title)}</h3>", "<ul>"]
    for reason in d.reasons:
        problem, fix = REASON_TEXT[reason]
        out.append(f'<li>{esc(problem)} <span class="fix">What to fix: {esc(fix)}</span></li>')
    out.append("</ul>")
    if not conflict:
        out.append(f"<p>{esc(_days_text(d))}</p>")
    if conflict:
        out.append("<p>All records for this candidate and job:</p>")
    out += _rows_table(app.rows)
    notes = list(d.notices)
    if notes:
        out.append('<ul class="note">')
        out += [_notice_li(n) for n in notes]
        out.append("</ul>")
    out.append("</div>")
    return out


def _review_section(summary: Summary) -> list[str]:
    items = summary.needs_review()
    out = ['<section id="needs-review">', "<h2>Needs review</h2>"]
    if not items:
        out.append("<p>Nothing needs review.</p>")
    else:
        out.append(f"<p>{esc(_plural(len(items), 'record'))} could not be checked automatically. "
                   "Conflicts are listed first. Line numbers refer to the exported file "
                   "(the header is line 1).</p>")
        for i, d in enumerate(items, 1):
            out += _review_item(i, d)
    out.append("</section>")
    return out


def _messages_section(summary: Summary) -> list[str]:
    groups = summary.stuck_by_manager()
    out = ['<section id="messages">', "<h2>Messages for hiring managers</h2>"]
    if not groups:
        out.append("<p>No stuck candidates, so there are no messages to send.</p>")
    else:
        out.append("<p>Copy each message into your usual email. Each one mentions only that "
                   "manager's own stuck candidates, longest-waiting first.</p>")
    for i, (manager, decisions) in enumerate(groups.items(), 1):
        text = manager_message(manager, decisions, summary)
        rows = text.count("\n") + 2
        out += [
            f'<div class="message" id="message-{i}">',
            f"<h3>To: {esc(manager)} ({esc(_plural(len(decisions), 'stuck candidate'))})</h3>",
            f'<textarea id="msg-{i}" readonly rows="{rows}" aria-label="Message for {esc(manager)}">'
            f"{esc(text)}</textarea>",
            f'<button type="button" class="copy" data-target="msg-{i}" '
            f"onclick=\"copyMessage('msg-{i}')\">Copy</button>",
            "</div>",
        ]
    out.append("</section>")
    return out


def _accounting_section(summary: Summary) -> list[str]:
    a = summary.accounting
    ok_rows = a.input_rows == a.duplicates_removed + a.rows_in_applications
    ok_apps = a.applications == a.stuck + a.on_track + a.rejected + a.needs_review

    def check(ok: bool) -> str:
        return '<span class="ok">adds up</span>' if ok else '<span class="bad">does NOT add up</span>'

    def tr(label: str, n: int) -> str:
        return f'<tr><td>{esc(label)}</td><td class="num">{esc(n)}</td></tr>'

    return [
        '<section id="accounting">',
        "<h2>Row accounting</h2>",
        "<p>Every row in the file is counted exactly once.</p>",
        "<table>",
        tr("Rows in the file", a.input_rows),
        tr("Duplicate rows removed", a.duplicates_removed),
        tr("Rows in applications", a.rows_in_applications),
        "</table>",
        f"<p>{esc(a.input_rows)} rows = {esc(a.duplicates_removed)} {'duplicate' if a.duplicates_removed == 1 else 'duplicates'} removed + "
        f"{esc(a.rows_in_applications)} rows in applications ({check(ok_rows)}).</p>",
        "<table>",
        tr("Applications", a.applications),
        tr("Stuck", a.stuck),
        tr("On track", a.on_track),
        tr("Rejected", a.rejected),
        tr("Needs review", a.needs_review),
        "</table>",
        f"<p>{esc(a.applications)} applications = {esc(a.stuck)} stuck + {esc(a.on_track)} on track + "
        f"{esc(a.rejected)} rejected + {esc(a.needs_review)} needs review ({check(ok_apps)}).</p>",
        "</section>",
    ]


def _empty_section(summary: Summary) -> list[str]:
    out = ['<section id="summary">', "<h2>Summary</h2>",
           "<p><strong>This export contains no applicants.</strong></p>"]
    notices = _file_notices(summary)
    if notices:
        out.append("<ul>")
        out += [_notice_li(n) for n in notices]
        out.append("</ul>")
    out.append("</section>")
    return out


def render(summary: Summary) -> str:
    """Return one HTML document: summary, Needs review (conflicts first, each
    with line numbers, problem and what to fix), one copyable message per
    manager (Summary.stuck_by_manager), and row accounting.

      * No external resources; inline CSS and a small inline copy script;
        messages live in read-only textareas so copying works without script.
      * A manager's message contains only that manager's stuck applications and
        only notices in models.MANAGER_VISIBLE_NOTICES.
      * Report date and source file name printed at the top.
      * Deterministic: same Summary -> byte-identical HTML.
    """
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        REPORT_MARKER,
        f"<title>Stuck candidates report {esc(summary.report_date.isoformat())}</title>",
        f"<style>\n{_CSS}\n</style>",
        "</head>",
        "<body>",
    ]
    parts += _header(summary)
    if summary.empty:
        parts += _empty_section(summary)
    else:
        parts += _summary_section(summary)
        parts += _review_section(summary)
        parts += _messages_section(summary)
        parts += _accounting_section(summary)
    parts += [f"<script>\n{_SCRIPT}\n</script>", "</body>", "</html>", ""]
    return "\n".join(parts)
