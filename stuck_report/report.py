"""Track D: render the self-contained HTML page (DoD §3.6). Contract only; not implemented yet."""

from __future__ import annotations

import html

from .models import Summary


def esc(value: object) -> str:
    """The single escaping helper. Every CSV-derived value goes through it."""
    return html.escape(str(value), quote=True)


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
    raise NotImplementedError
