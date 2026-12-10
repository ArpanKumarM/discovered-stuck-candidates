"""Render the self-contained HTML page (DoD §3.6).

The page is for a non-technical office manager who uses it every Monday:
  1. a sticky header with quick links, and summary cards
     (stuck, needs review, on track, rejected),
  2. one copyable subject + message per hiring manager (first, so they are
     reachable without scrolling past review items),
  3. Needs review: common issues, filter chips, compact expandable items
     (conflicts first and open),
  4. notes for the office manager (candidates with several applications grouped),
  5. file details and row accounting (collapsed).

Presentation only: every count and outcome comes from the Summary unchanged.
Every CSV-derived value goes through esc(). The output depends only on the
Summary, so the same Summary always renders to byte-identical HTML.
Plain CSS and vanilla JS; no external resources.
"""

from __future__ import annotations

import html

from .models import (MANAGER_VISIBLE_NOTICES, Decision, Notice, NoticeKind,
                     Outcome, Reason, Row, Summary, match_status,
                     normalize_text)
from .rules import LIMITS, NEXT_ACTIONS, reason_text

#: Identifies a file as one of our reports. The CLI only ever replaces an
#: existing output file that contains this marker.
REPORT_MARKER = '<meta name="generator" content="stuck_report">'


def esc(value: object) -> str:
    """The single escaping helper. Every CSV-derived value goes through it."""
    return html.escape(str(value), quote=True)


#: Reason -> (the problem in plain English, what to fix). Covers every Reason.
REASON_TEXT: dict[Reason, tuple[str, str]] = {
    Reason.UNREADABLE_ROW: (
        "This line could not be read: it has the wrong number of fields.",
        "Check this record in Discovered and export again. The line is shown below as it appears in the file."),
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
        "This status isn't one the report recognises yet, so it can't tell whether a follow-up is due.",
        "Check the status is correct in Discovered (no need to change it if it is), "
        "then let us know whether the report should recognise it."),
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

#: Short labels for tags and filter chips.
REASON_TAG: dict[Reason, str] = {
    Reason.UNREADABLE_ROW: "Unreadable line",
    Reason.MISSING_EMAIL: "No email",
    Reason.MISSING_JOB_TITLE: "No job title",
    Reason.CONFLICT: "Conflicting records",
    Reason.MISSING_STATUS: "No status",
    Reason.UNKNOWN_STATUS: "Unrecognised status",
    Reason.MISSING_MANAGER: "No hiring manager",
    Reason.MISSING_DATE: "No status date",
    Reason.INVALID_DATE: "Unreadable date",
}

_FILE_NOTICE_TITLES: dict[NoticeKind, str] = {
    NoticeKind.DUPLICATE_REMOVED: "Duplicate removed",
    NoticeKind.IGNORED_FIELDS_DIFFER: "Duplicate with small differences",
    NoticeKind.UNKNOWN_COLUMNS: "Columns not used",
    NoticeKind.BLANK_LINES: "Blank lines skipped",
    NoticeKind.NAME_MISSING: "Candidate name missing",
}

_OUTCOME_LABEL = {
    Outcome.STUCK: "stuck",
    Outcome.ON_TRACK: "on track",
    Outcome.REJECTED: "rejected",
    Outcome.NEEDS_REVIEW: "needs review",
}

_CSS = """
:root{--bg:#f5f6f8;--card:#fff;--ink:#1f2933;--muted:#5f6b7a;--line:#e3e7ec;
--blue:#1d4ed8;--blue-d:#1e40af;--green:#15803d;--amber:#b45309;--amber-bg:#fff7ed;
--violet:#6d28d9;--violet-bg:#f5f3ff;--green-bg:#f0fdf4;--grey-bg:#f3f4f6;--red:#b91c1c}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:84px}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:0 20px}
.top{position:sticky;top:0;z-index:10;background:#fff;border-bottom:1px solid var(--line);box-shadow:0 1px 2px rgba(0,0,0,.04)}
.top .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding-top:12px;padding-bottom:12px}
.top h1{font-size:20px;margin:0}
.meta{margin:2px 0 0;color:var(--muted);font-size:13px}
nav{display:flex;gap:6px;flex-wrap:wrap}
nav a{display:inline-flex;align-items:center;gap:6px;padding:7px 12px;border-radius:8px;color:var(--ink);text-decoration:none;font-weight:600;font-size:14px;border:1px solid var(--line);background:#fff}
nav a:hover,nav a:focus-visible{border-color:var(--blue);color:var(--blue)}
.pill{display:inline-block;min-width:22px;padding:1px 7px;border-radius:999px;background:var(--grey-bg);color:var(--ink);font-size:12px;font-weight:700;text-align:center}
main{padding:20px 0 48px}
section{margin-top:28px}
h2{font-size:19px;margin:0 0 4px;display:flex;align-items:center;gap:8px}
h3{font-size:16px;margin:0}
.hint{color:var(--muted);margin:0 0 14px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.card{display:block;background:var(--card);border:1px solid var(--line);border-top:4px solid var(--line);border-radius:10px;padding:14px 16px;color:inherit;text-decoration:none}
a.card:hover,a.card:focus-visible{box-shadow:0 2px 8px rgba(0,0,0,.08)}
.card .num{display:block;font-size:32px;font-weight:700;line-height:1.1}
.card .label{display:block;font-weight:700;margin-top:2px}
.card .sub{display:block;color:var(--muted);font-size:13px}
.card.stuck{border-top-color:var(--amber)}.card.stuck .num{color:var(--amber)}
.card.review{border-top-color:var(--violet)}.card.review .num{color:var(--violet)}
.card.ok{border-top-color:var(--green)}.card.ok .num{color:var(--green)}
.card.rejected{border-top-color:#9ca3af}.card.rejected .num{color:var(--muted)}
.rowcheck{margin:10px 2px 0;color:var(--muted);font-size:13px}
.rowcheck a{color:var(--blue)}
.jump{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 12px}
.jump a{padding:4px 10px;border-radius:999px;background:#fff;border:1px solid var(--line);color:var(--ink);text-decoration:none;font-size:13px}
.jump a:hover{border-color:var(--blue);color:var(--blue)}
.message{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:14px}
.msg-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:6px}
.msg-title{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.badge{font-size:12px;font-weight:700;padding:3px 9px;border-radius:999px;background:var(--amber-bg);color:var(--amber)}
.field-label{display:block;font-size:12px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin:10px 0 4px}
.field-row{display:flex;gap:8px}
.field-row input{flex:1;min-width:0}
input[readonly],textarea[readonly]{width:100%;font:inherit;color:var(--ink);background:#fafbfc;border:1px solid var(--line);border-radius:8px;padding:8px 10px}
textarea[readonly]{resize:vertical;line-height:1.45;font-size:14px}
.actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.btn{font:inherit;font-weight:700;border-radius:8px;cursor:pointer;padding:9px 16px;border:1px solid transparent;transition:background .15s}
.btn.primary{background:var(--blue);color:#fff;font-size:15px;padding:10px 20px}
.btn.primary:hover{background:var(--blue-d)}
.btn.secondary{background:#fff;color:var(--blue);border-color:#c7d2fe;white-space:nowrap}
.btn.secondary:hover{background:#eef2ff}
.btn:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
.btn.copied,.btn.copied:hover{background:var(--green);color:#fff;border-color:var(--green)}
.btn.failed,.btn.failed:hover{background:var(--red);color:#fff;border-color:var(--red)}
.copy-status{font-size:13px;color:var(--green);font-weight:600}
.copy-status:empty{display:none}
.copy-status.failed{color:var(--red)}
.overdue{background:var(--amber-bg);border:1px solid #fed7aa;border-left:4px solid var(--amber);border-radius:10px;padding:12px 16px;margin-bottom:14px}
.overdue h3{font-size:14px;color:var(--amber);text-transform:uppercase;letter-spacing:.04em;margin-bottom:4px}
.overdue ul{margin:6px 0 0;padding-left:18px}.overdue li{margin:4px 0}
.overdue .blocker{color:var(--amber);font-weight:600}
.tag.over{background:var(--amber-bg);color:var(--amber);font-weight:600}
.card .sub.over{color:var(--amber);font-weight:600}
.common{background:var(--violet-bg);border:1px solid #ddd6fe;border-radius:10px;padding:12px 16px;margin-bottom:14px}
.common h3{font-size:14px;color:var(--violet);text-transform:uppercase;letter-spacing:.04em;margin-bottom:6px}
.common ul{margin:0;padding-left:18px}
.common li{margin:4px 0}
.common .fix{display:block;color:var(--muted)}
.filters{display:none;gap:6px;flex-wrap:wrap;margin:0 0 10px;align-items:center}
.js .filters{display:flex}
.chip{font:inherit;font-size:13px;padding:5px 11px;border-radius:999px;border:1px solid var(--line);background:#fff;cursor:pointer;color:var(--ink)}
.chip[aria-pressed="true"]{background:var(--ink);color:#fff;border-color:var(--ink)}
.showing{font-size:13px;color:var(--muted);margin-left:4px}
.review-list{display:flex;flex-direction:column;gap:8px}
.item{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--violet);border-radius:8px}
.item.conflict{border-left-color:var(--red)}
.item[hidden]{display:none}
.item>summary{cursor:pointer;list-style:none;display:grid;grid-template-columns:14px 120px 1fr auto auto;gap:10px;align-items:center;padding:10px 14px}
.item>summary:hover{background:#fafbfc}
.item>summary::-webkit-details-marker{display:none}
.item>summary::before{content:"\\25B6";display:inline-block;color:var(--muted);font-size:10px;line-height:1;text-align:center;transition:transform .15s}
.item[open]>summary::before{transform:rotate(90deg)}
.item>summary:focus-visible{outline:3px solid #93c5fd;outline-offset:-3px;border-radius:8px}
.lines{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
.who{font-weight:600;overflow-wrap:anywhere}
.who .job{font-weight:400;color:var(--muted)}
.tags{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}
.tag{font-size:12px;padding:2px 8px;border-radius:999px;background:var(--violet-bg);color:var(--violet);white-space:nowrap}
.tag.conflict{background:#fef2f2;color:var(--red)}
.days{font-size:13px;color:var(--muted);white-space:nowrap;min-width:64px;text-align:right}
.item .body{padding:0 14px 14px;border-top:1px solid var(--line)}
.problems{margin:10px 0;padding-left:18px}
.problems li{margin:4px 0}
.problems .fix{display:block;font-weight:600}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;background:#fafbfc}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.blank{color:#9ca3af;font-style:italic}
.raw{font-family:ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.note{color:var(--muted);font-size:13px;margin:6px 0 0}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:12px}
.panel h3{margin-bottom:6px}
.panel ul{margin:0;padding-left:18px}
.outcome{font-size:12px;color:var(--muted)}
.fold{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:12px}
.fold>summary{cursor:pointer;padding:12px 16px;font-weight:600}
.fold>div{padding:0 16px 14px}
.ok-text{color:var(--green);font-weight:600}.bad-text{color:var(--red);font-weight:600}
.empty{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:28px;text-align:center;font-size:17px}
@media (max-width:760px){
 .cards{grid-template-columns:repeat(2,1fr)}
 .item>summary{grid-template-columns:14px 1fr auto;grid-template-areas:"arrow who days" "arrow lines lines" "arrow tags tags";row-gap:4px}
 .item>summary::before{grid-area:arrow;align-self:start;margin-top:5px}
 .item>summary .who{grid-area:who}.item>summary .days{grid-area:days}
 .item>summary .lines{grid-area:lines}.item>summary .tags{grid-area:tags;justify-content:flex-start}
 .field-row{flex-direction:column}
 .top{position:static}
 html{scroll-padding-top:12px}
 .msg-head .actions{width:100%}.msg-head .btn.primary{width:100%}
}
@media (max-width:420px){.cards{grid-template-columns:1fr 1fr}.card .num{font-size:26px}.wrap{padding:0 12px}}
@media print{.top{position:static;box-shadow:none}nav,.filters,.btn,.jump,.copy-status{display:none!important}
 body{background:#fff}.message,.item,.card,.panel,.fold{break-inside:avoid}
 textarea[readonly]{border:none;resize:none;height:auto}}
""".strip()

# Copy behaviour is unchanged from the version checked by hand in a browser:
# the async Clipboard API in a secure context (file:// pages count), otherwise
# select the field and execCommand('copy'). Only the feedback is richer.
_SCRIPT = """
document.documentElement.classList.add('js');
function copyMessage(id){
  var t=document.getElementById(id);
  var b=document.querySelector('[data-target="'+id+'"]');
  var s=document.getElementById('status-'+id);
  var label=b?b.getAttribute('data-label'):'';
  function show(ok){
    if(b){b.classList.remove('copied','failed');b.classList.add(ok?'copied':'failed');
      b.textContent=ok?'Copied \\u2713':'Copy failed';}
    if(s){s.className='copy-status'+(ok?'':' failed');
      s.textContent=ok?'Copied. Paste it into your email.':'Could not copy automatically. The text is selected: press Ctrl+C (\\u2318C on a Mac).';}
    setTimeout(function(){if(b){b.classList.remove('copied','failed');b.textContent=label;}
      if(s){s.textContent='';}},2500);
  }
  function fallback(){t.focus();t.select();var ok=false;try{ok=document.execCommand('copy');}catch(e){}show(ok);}
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t.value).then(function(){show(true);},fallback);}
  else{fallback();}
}
function openAccounting(){var d=document.querySelector('#accounting details');if(d){d.open=true;}}
function openItem(id){filterReview('all');var d=document.getElementById(id);if(d){d.open=true;}}
function filterReview(reason){
  var items=document.querySelectorAll('#needs-review .item');var shown=0;
  items.forEach(function(it){var on=reason==='all'||(' '+it.getAttribute('data-reasons')+' ').indexOf(' '+reason+' ')>=0;
    it.hidden=!on;if(on){shown++;}});
  document.querySelectorAll('#needs-review .chip').forEach(function(c){
    c.setAttribute('aria-pressed',c.getAttribute('data-filter')===reason?'true':'false');});
  var out=document.getElementById('review-showing');
  if(out){out.textContent=reason==='all'?'':'Showing '+shown+' of '+items.length;}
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


def _clean(text: str) -> str:
    return " ".join(text.split())


def _message_who(row: Row) -> str:
    """Candidate in a manager's message: name plus email, so two people with
    the same name (even for the same job) can be told apart."""
    name, email = _clean(row.name), row.email.strip()
    if name and email:
        return f"{name} ({email})"
    return _display_name(row)


def _display_name(row: Row) -> str:
    """Candidate name, or the email with 'name missing' when the name is blank."""
    name = _clean(row.name)
    if name:
        return name
    email = row.email.strip()
    return f"{email} (name missing)" if email else "(name and email missing)"


def _job(row: Row) -> str:
    return _clean(row.job_title) or "(no job title)"


def _status_value(d: Decision) -> str:
    return d.status.value if d.status is not None else _clean(d.application.row.status)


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


def _days_short(d: Decision) -> str:
    if d.days_in_status is None:
        return "days unknown"
    return _plural(d.days_in_status, "day")


def _days_text(d: Decision) -> str:
    """Days in status for a review item, where known."""
    if d.days_in_status is None:
        return "Days in status: unknown."
    text = f"Days in status: {_plural(d.days_in_status, 'day')}"
    limit = _limit(d)
    if limit is not None:
        over = d.is_over_limit if d.is_over_limit is not None else d.days_in_status > limit
        text += f" (limit {limit}; {'over' if over else 'within'} the limit)"
    return text + "."


# ---------------------------------------------------------------------------
# Manager messages (plain text; only that manager's stuck applications)
# ---------------------------------------------------------------------------

def manager_subject(manager: str, decisions: list[Decision], summary: Summary) -> str:
    """Email subject for one manager. Counts only that manager's candidates."""
    n = len(decisions)
    return (f"Hiring follow-up: {_plural(n, 'candidate')} past the status limit "
            f"(as of {summary.report_date.isoformat()})")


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
        out.append(f"{i}. {_message_who(row)} - {_clean(row.job_title)}")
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

def _header(summary: Summary, n_messages: int, n_review: int) -> list[str]:
    nav = []
    if not summary.empty:
        nav = [
            '<nav aria-label="Sections">',
            f'<a href="#messages">Messages <span class="pill">{esc(n_messages)}</span></a>',
            f'<a href="#needs-review">Needs review <span class="pill">{esc(n_review)}</span></a>',
            '<a href="#details">File details</a>',
            "</nav>",
        ]
    return [
        '<header class="top"><div class="wrap">',
        "<div>",
        "<h1>Stuck candidates report</h1>",
        f'<p class="meta">Report date <strong>{esc(summary.report_date.isoformat())}</strong>'
        f' &middot; from <strong>{esc(summary.source_name)}</strong></p>',
        "</div>",
        *nav,
        "</div></header>",
    ]


def _summary_section(summary: Summary) -> list[str]:
    a = summary.accounting
    managers = summary.stuck_by_manager()
    n_over = len(over_limit_in_review(summary.needs_review()))
    ok = (a.input_rows == a.duplicates_removed + a.rows_in_applications
          and a.applications == a.stuck + a.on_track + a.rejected + a.needs_review)
    return [
        '<section id="summary" aria-label="Summary">',
        '<div class="cards">',
        f'<a class="card stuck" href="#messages"><span class="num">{esc(a.stuck)}</span>'
        f'<span class="label">Stuck</span>'
        f'<span class="sub">across {esc(_plural(len(managers), "hiring manager"))}</span></a>',
        f'<a class="card review" href="#needs-review"><span class="num">{esc(a.needs_review)}</span>'
        f'<span class="label">Needs review</span><span class="sub">fix in Discovered</span>'
        + (f'<span class="sub over">incl. {esc(n_over)} over the limit</span>' if n_over else "")
        + "</a>",
        f'<div class="card ok"><span class="num">{esc(a.on_track)}</span>'
        f'<span class="label">On track</span><span class="sub">no action needed</span></div>',
        f'<div class="card rejected"><span class="num">{esc(a.rejected)}</span>'
        f'<span class="label">Rejected</span><span class="sub">counted, not messaged</span></div>',
        "</div>",
        f'<p class="rowcheck">{esc(_plural(a.input_rows, "row"))} read &middot; '
        f'{esc(_plural(a.duplicates_removed, "duplicate"))} removed &middot; '
        f'{esc(_plural(a.applications, "application"))} &middot; '
        + ('every row accounted for' if ok else '<span class="bad-text">counts do NOT add up</span>')
        + ' &middot; <a href="#accounting" onclick="openAccounting()">see how</a></p>',
        "</section>",
    ]


def _messages_section(summary: Summary) -> list[str]:
    groups = summary.stuck_by_manager()
    out = ['<section id="messages">', "<h2>Messages for hiring managers</h2>"]
    if not groups:
        out.append('<p class="hint">No stuck candidates, so there are no messages to send.</p>')
        out.append("</section>")
        return out
    out.append('<p class="hint">Copy the subject and message into a new email to each manager. '
               "Each message lists only that manager's own stuck candidates, longest-waiting first.</p>")
    if len(groups) > 1:
        out.append('<div class="jump" aria-label="Jump to a manager">')
        for i, (manager, decisions) in enumerate(groups.items(), 1):
            out.append(f'<a href="#message-{i}">{esc(manager)} ({esc(len(decisions))})</a>')
        out.append("</div>")
    for i, (manager, decisions) in enumerate(groups.items(), 1):
        text = manager_message(manager, decisions, summary)
        subject = manager_subject(manager, decisions, summary)
        rows = min(text.count("\n") + 2, 12)
        out += [
            f'<article class="message" id="message-{i}">',
            '<div class="msg-head">',
            '<div class="msg-title">',
            f"<h3>To: {esc(manager)}</h3>",
            f'<span class="badge">{esc(_plural(len(decisions), "stuck candidate"))}</span>',
            "</div>",
            '<div class="actions">',
            f'<span id="status-msg-{i}" class="copy-status" role="status" aria-live="polite"></span>',
            f'<button type="button" class="btn primary" data-target="msg-{i}" '
            f"data-label=\"Copy message\" onclick=\"copyMessage('msg-{i}')\">Copy message</button>",
            "</div>",
            "</div>",
            f'<label class="field-label" for="subj-{i}">Subject</label>',
            '<div class="field-row">',
            f'<input id="subj-{i}" type="text" readonly value="{esc(subject)}">',
            f'<button type="button" class="btn secondary" data-target="subj-{i}" '
            f"data-label=\"Copy subject\" onclick=\"copyMessage('subj-{i}')\">Copy subject</button>",
            "</div>",
            f'<span id="status-subj-{i}" class="copy-status" role="status" aria-live="polite"></span>',
            f'<label class="field-label" for="msg-{i}">Message</label>',
            f'<textarea id="msg-{i}" readonly rows="{rows}">{esc(text)}</textarea>',
            "</article>",
        ]
    out.append("</section>")
    return out


def over_limit_in_review(items: list[Decision]) -> list[Decision]:
    """Review items already over their status limit. Presentation only: they
    stay counted in Needs review (never in Stuck). Conflicts are excluded
    explicitly: their rows disagree, so being over the limit isn't established."""
    return [d for d in items
            if d.outcome is Outcome.NEEDS_REVIEW and d.is_over_limit is True
            and Reason.CONFLICT not in d.reasons and Reason.UNREADABLE_ROW not in d.reasons]


def _over_limit_box(items: list[Decision], over: list[Decision]) -> list[str]:
    if not over:
        return []
    index = {id(d): i for i, d in enumerate(items, 1)}
    out = ['<div class="overdue" id="over-limit">',
           f"<h3>Over the limit, but not in any message ({esc(len(over))})</h3>",
           '<p class="hint">These have been in their status longer than the limit, but can\'t go '
           "in a manager's message until the problem shown is fixed. They are counted in "
           "Needs review only, not in Stuck.</p>", "<ul>"]
    for d in sorted(over, key=lambda d: -(d.days_in_status or 0)):
        r = d.application.row
        blockers = ", ".join(REASON_TAG[x].lower() for x in d.reasons)
        out.append(f'<li><a href="#review-{index[id(d)]}" onclick="openItem(\'review-{index[id(d)]}\')">{esc(_lines_text(d.application.lines).capitalize())}</a> '
                   f"&middot; <strong>{esc(_display_name(r))}</strong> &middot; {esc(_job(r))}: "
                   f"{esc(_stuck_reason(d))} &middot; <span class=\"blocker\">{esc(blockers)}</span></li>")
    out += ["</ul>", "</div>"]
    return out


def _unknown_statuses(d: Decision) -> list[str]:
    """Every distinct unrecognised status across the application's rows (a
    conflict has several rows), in file order."""
    found: list[str] = []
    for r in d.application.rows:
        value = _clean(r.status)
        if r.readable and value and match_status(r.status) is None and value not in found:
            found.append(value)
    return found


def _common_issues(summary: Summary, items: list[Decision]) -> list[str]:
    """Patterns shared by several review items, e.g. every Electrician without
    a manager. Grouping only; counts come from the review items themselves."""
    all_jobs: dict[str, int] = {}
    for d in summary.decisions:
        r = d.application.row
        if r.readable and not d.application.conflict:
            all_jobs[normalize_text(r.job_title)] = all_jobs.get(normalize_text(r.job_title), 0) + 1

    groups: dict[tuple[Reason, str], list[Decision]] = {}
    for d in items:
        for reason in d.reasons:
            if reason in (Reason.CONFLICT, Reason.UNREADABLE_ROW):
                continue   # conflicts are listed first anyway; unreadable lines are one-offs
            r = d.application.row
            if reason is Reason.MISSING_MANAGER:
                details = [_clean(r.job_title)]
            elif reason is Reason.UNKNOWN_STATUS:
                details = _unknown_statuses(d)
            else:
                details = [""]
            for detail in details:
                groups.setdefault((reason, detail), []).append(d)

    lines = []
    order = list(Reason)
    for (reason, detail), ds in sorted(groups.items(),
                                       key=lambda kv: (-len(kv[1]), order.index(kv[0][0]), kv[0][1])):
        n = len(ds)
        # A specific pattern (same job, same unrecognised status) is worth
        # pointing out at 2 records; a generic problem only at 3 or more.
        if n < (2 if detail else 3):
            continue
        where = _lines_text([ln for d in ds for ln in d.application.lines])
        if reason is Reason.MISSING_MANAGER and detail:
            total = all_jobs.get(normalize_text(detail), 0)
            scope = (f"all {n} {detail} applications in this export" if total == n
                     else f"{n} {detail} applications")
            head = f"No hiring manager on {scope}"
            fix = f"Add the hiring manager for these {detail} applications in Discovered."
        elif reason is Reason.UNKNOWN_STATUS and detail:
            head = f'{n} records have the status "{detail}", which the report doesn\'t recognise yet'
            fix = (f'Check that "{detail}" is correct (no need to change it), then let us know '
                   f"whether the report should recognise it and whether it needs follow-up.")
        else:
            head = f"{n} records: {REASON_TAG[reason].lower()}"
            fix = REASON_TEXT[reason][1]
        lines.append(f"<li><strong>{esc(head)}</strong> ({esc(where)})"
                     f'<span class="fix">{esc(fix)}</span></li>')
    if not lines:
        return []
    return ['<div class="common">', "<h3>Common issues</h3>", "<ul>", *lines, "</ul>", "</div>"]


_ROW_HEADERS = ("Line", "Candidate Name", "Email", "Job Title", "Hiring Manager", "Status", "Status Date")


def _rows_table(rows: list[Row]) -> list[str]:
    out = ['<div class="table-wrap"><table>',
           "<tr>" + "".join(f"<th>{esc(h)}</th>" for h in _ROW_HEADERS) + "</tr>"]
    for r in rows:
        if not r.readable:
            out.append(f'<tr><td class="num">{esc(r.line)}</td>'
                       f'<td colspan="6"><span class="raw">{esc(r.raw_text)}</span></td></tr>')
            continue
        cells = (r.name, r.email, r.job_title, r.manager, r.status, r.status_date)
        tds = [f'<td class="num">{esc(r.line)}</td>']
        tds += [f"<td>{esc(c)}</td>" if c.strip() else '<td><span class="blank">(blank)</span></td>'
                for c in cells]
        out.append("<tr>" + "".join(tds) + "</tr>")
    out.append("</table></div>")
    return out


def _review_item(i: int, d: Decision, over: bool = False) -> list[str]:
    app = d.application
    conflict = Reason.CONFLICT in d.reasons
    r0 = app.row
    if r0.readable:
        who = (f'{esc(_display_name(r0))} <span class="job">&middot; {esc(_job(r0))}</span>')
    else:
        who = '<span class="job">Line could not be read</span>'
    tags = []
    for reason in d.reasons:
        label = REASON_TAG[reason]
        if reason is Reason.UNKNOWN_STATUS:
            label += ": " + ", ".join(f'"{v}"' for v in _unknown_statuses(d))
        cls = "tag conflict" if reason is Reason.CONFLICT else "tag"
        tags.append(f'<span class="{cls}">{esc(label)}</span>')
    if over:
        tags.append('<span class="tag over">Over the limit</span>')
    reasons_attr = " ".join(r.value for r in d.reasons)
    out = [
        f'<details class="item{" conflict" if conflict else ""}" id="review-{i}" '
        f'data-reasons="{esc(reasons_attr)}"{" open" if conflict else ""}>',
        "<summary>",
        f'<span class="lines">{esc(_lines_text(app.lines).capitalize())}</span>',
        f'<span class="who">{who}</span>',
        f'<span class="tags">{"".join(tags)}</span>',
        f'<span class="days">{"" if conflict else esc(_days_short(d))}</span>',
        "</summary>",
        '<div class="body">',
        '<ul class="problems">',
    ]
    for reason in d.reasons:
        problem, fix = REASON_TEXT[reason]
        out.append(f'<li>{esc(problem)}<span class="fix">What to fix: {esc(fix)}</span></li>')
    out.append("</ul>")
    if conflict:
        out.append('<p class="note">All records for this candidate and job:</p>')
    else:
        out.append(f'<p class="note">{esc(_days_text(d))}</p>')
    out += _rows_table(app.rows)
    for n in d.notices:
        title = _FILE_NOTICE_TITLES.get(n.kind, "Note")
        out.append(f'<p class="note"><strong>{esc(title)}:</strong> {esc(n.message)}</p>')
    if d.group is not None:   # constant size: the shared list is shown once, in Notes
        out.append('<p class="note"><strong>Also applied for other jobs:</strong> '
                   'see <a href="#notes">Notes for you</a>.</p>')
    out += ["</div>", "</details>"]
    return out


def _review_section(summary: Summary) -> list[str]:
    items = summary.needs_review()
    out = ['<section id="needs-review">',
           f'<h2>Needs review <span class="pill">{esc(len(items))}</span></h2>']
    if not items:
        out += ['<p class="hint">Nothing needs review.</p>', "</section>"]
        return out
    out.append(f'<p class="hint">{esc(_plural(len(items), "record"))} could not be checked '
               "automatically. Fix them in Discovered and they will be checked next time. "
               "Click a row for details. Line numbers refer to the export file (the header is line 1).</p>")
    over = over_limit_in_review(items)
    out += _over_limit_box(items, over)
    out += _common_issues(summary, items)

    counts: dict[Reason, int] = {}
    for d in items:
        for reason in d.reasons:
            counts[reason] = counts.get(reason, 0) + 1
    out.append('<div class="filters" role="group" aria-label="Filter review items">')
    out.append(f'<button type="button" class="chip" data-filter="all" aria-pressed="true" '
               f"onclick=\"filterReview('all')\">All ({esc(len(items))})</button>")
    for reason in sorted(counts, key=lambda r: (-counts[r], list(Reason).index(r))):
        if reason in counts:
            out.append(f'<button type="button" class="chip" data-filter="{esc(reason.value)}" '
                       f'aria-pressed="false" onclick="filterReview(\'{esc(reason.value)}\')">'
                       f"{esc(REASON_TAG[reason])} ({esc(counts[reason])})</button>")
    out.append('<span id="review-showing" class="showing" aria-live="polite"></span>')
    out.append("</div>")

    out.append('<div class="review-list">')
    over_ids = {id(d) for d in over}
    for i, d in enumerate(items, 1):
        out += _review_item(i, d, id(d) in over_ids)
    out.append("</div>")
    out.append("</section>")
    return out


def _application_label(d: Decision) -> str:
    r = d.application.row
    label = f"{_job(r)} ({_lines_text(d.application.lines)}, {_OUTCOME_LABEL[d.outcome]}"
    if d.outcome is Outcome.STUCK and d.manager:
        label += f", in {d.manager}'s message"
    return label + ")"


def _notes_section(summary: Summary) -> list[str]:
    groups = summary.candidate_groups
    nameless = [d for d in summary.decisions
                if any(n.kind is NoticeKind.NAME_MISSING for n in d.notices)]
    if not groups and not nameless:
        return []
    out = ['<section id="notes">', "<h2>Notes for you</h2>",
           '<p class="hint">For your information only. None of this appears in the managers\' messages.</p>']
    if groups:
        out += ['<div class="panel">',
                f"<h3>{esc(_plural(len(groups), 'candidate'))} applied for more than one job</h3>",
                '<div class="table-wrap"><table>',
                "<tr><th>Candidate</th><th>Applications</th></tr>"]
        for g in groups:
            apps = [esc(_application_label(summary.decisions[i])) for i in g.decision_indexes]
            if g.unknown_job_records:
                apps.append(f'<span class="outcome">plus {esc(_plural(g.unknown_job_records, "record"))} '
                            "with no job title</span>")
            out.append(f"<tr><td>{esc(g.name or g.email)}</td><td>{'<br>'.join(apps)}</td></tr>")
        out += ["</table></div>", "</div>"]
    if nameless:
        out += ['<div class="panel">',
                f"<h3>{esc(_plural(len(nameless), 'record'))} without a candidate name</h3>",
                "<ul>"]
        for d in nameless:
            r = d.application.row
            email = r.email.strip() or "no email either"
            out.append(f"<li>{esc(_lines_text(d.application.lines).capitalize())}: {esc(email)} "
                       f'&middot; {esc(_job(r))} <span class="outcome">({esc(_OUTCOME_LABEL[d.outcome])})</span></li>')
        out += ["</ul>", "</div>"]
    out.append("</section>")
    return out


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


def _notice_li(n: Notice) -> str:
    where = f" ({esc(_lines_text(n.lines))})" if n.lines else ""
    title = _FILE_NOTICE_TITLES.get(n.kind, "Note")
    return f"<li><strong>{esc(title)}:</strong> {esc(n.message)}{where}</li>"


def _details_section(summary: Summary) -> list[str]:
    notices = _file_notices(summary)
    out = ['<section id="details">', "<h2>File details</h2>"]
    if notices:
        out += ['<div class="panel">', "<h3>About the file</h3>", "<ul>",
                *[_notice_li(n) for n in notices], "</ul>", "</div>"]
    else:
        out.append('<p class="hint">No duplicates, unused columns or blank lines in this file.</p>')
    out.append("</section>")
    return out


def _accounting_section(summary: Summary) -> list[str]:
    a = summary.accounting
    ok_rows = a.input_rows == a.duplicates_removed + a.rows_in_applications
    ok_apps = a.applications == a.stuck + a.on_track + a.rejected + a.needs_review

    def check(ok: bool) -> str:
        return '<span class="ok-text">adds up</span>' if ok else '<span class="bad-text">does NOT add up</span>'

    def tr(label: str, n: int) -> str:
        return f'<tr><td>{esc(label)}</td><td class="num">{esc(n)}</td></tr>'

    dup_word = "duplicate" if a.duplicates_removed == 1 else "duplicates"
    return [
        '<section id="accounting">',
        '<details class="fold">',
        "<summary>Row accounting: how every row in the file was counted</summary>",
        "<div>",
        "<table>",
        tr("Rows in the file", a.input_rows),
        tr("Duplicate rows removed", a.duplicates_removed),
        tr("Rows in applications", a.rows_in_applications),
        "</table>",
        f"<p>{esc(a.input_rows)} rows = {esc(a.duplicates_removed)} {dup_word} removed + "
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
        "</div>",
        "</details>",
        "</section>",
    ]


def _empty_section(summary: Summary) -> list[str]:
    out = ['<section id="summary">',
           '<div class="empty"><strong>This export contains no applicants.</strong></div>']
    notices = _file_notices(summary)
    if notices:
        out += ['<div class="panel" style="margin-top:12px">', "<ul>",
                *[_notice_li(n) for n in notices], "</ul>", "</div>"]
    out.append("</section>")
    return out


def render(summary: Summary) -> str:
    """Return one HTML document (see module docstring for the layout).

      * No external resources; inline CSS and a small inline script; messages
        live in read-only fields so copying by hand works without script.
      * A manager's subject and message contain only that manager's stuck
        applications and only notices in models.MANAGER_VISIBLE_NOTICES.
      * Report date and source file name printed at the top.
      * Deterministic: same Summary -> byte-identical HTML.
    """
    n_messages = len(summary.stuck_by_manager())
    n_review = summary.accounting.needs_review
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
    parts += _header(summary, n_messages, n_review)
    parts.append('<main class="wrap">')
    if summary.empty:
        parts += _empty_section(summary)
    else:
        parts += _summary_section(summary)
        parts += _messages_section(summary)
        parts += _review_section(summary)
        parts += _notes_section(summary)
        parts += _details_section(summary)
        parts += _accounting_section(summary)
    parts.append("</main>")
    parts += [f"<script>\n{_SCRIPT}\n</script>", "</body>", "</html>", ""]
    return "\n".join(parts)
