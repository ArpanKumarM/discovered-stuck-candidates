"""End-to-end tests through the command line (python -m stuck_report)."""

import errno
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import pytest

import expected_sample as X
import make_large
from stuck_report import cli, report

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample.csv"
MESSY = ROOT / "tests" / "fixtures" / "messy_export.csv"
RD = "2026-12-01"

# Worked out by hand from the commented fixture plan, not from the tool.
MESSY_EXPECTED = dict(
    input_rows=23, duplicates_removed=1, rows_in_applications=22, applications=21,
    stuck=5, on_track=4, rejected=1, needs_review=11,
)
MESSY_STUCK = {"Dana Wu": [2, 9, 25], "Mike Torres": [3, 19]}
MESSY_REVIEW_REASONS = dict(
    conflict=1, missing_manager=3, unknown_status=2, missing_status=2, invalid_date=2,
    missing_email=3, missing_job_title=1, missing_date=2, unreadable_row=1,
)


def run_cli(*args, cwd=ROOT, timeout=60):
    """Run the real command in a subprocess, as the office manager would."""
    proc = subprocess.run([sys.executable, "-m", "stuck_report", *map(str, args)],
                          cwd=cwd, capture_output=True, text=True, timeout=timeout,
                          env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin"})
    return proc.returncode, proc.stdout, proc.stderr


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stuck_counts(stdout: str) -> dict:
    m = re.search(r"^Stuck: (\d+)(?: \((.*)\))?$", stdout, re.M)
    per = dict((name, int(n)) for name, n in re.findall(r"([^,]+?) (\d+)(?:, |$)", m[2] or ""))
    return {"total": int(m[1]), "by_manager": per}


def textareas(html: str) -> list[str]:
    return re.findall(r"<textarea[^>]*>(.*?)</textarea>", html, re.S)


# --- normal and messy input -------------------------------------------------

def test_sample_report(tmp_path):
    before = sha(SAMPLE)
    out = tmp_path / "sample.html"
    code, stdout, stderr = run_cli(SAMPLE, "--date", RD, "--out", out)
    assert code == 0, stderr
    assert out.is_file() and report.REPORT_MARKER in out.read_text()
    assert f"Report written: {out}" in stdout
    assert "47 rows read: 1 duplicate(s) removed, 44 applications." in stdout
    assert stuck_counts(stdout) == {"total": 18, "by_manager": {"Dana Wu": 13, "Mike Torres": 5}}
    assert "Needs review: 16   On track: 6   Rejected: 4" in stdout
    assert sha(SAMPLE) == before                                    # AC20 input untouched


def test_sample_report_is_repeatable(tmp_path):                     # AC20
    a, b = tmp_path / "a.html", tmp_path / "b.html"
    assert run_cli(SAMPLE, "--date", RD, "--out", a)[0] == 0
    assert run_cli(SAMPLE, "--date", RD, "--out", b)[0] == 0
    assert a.read_bytes() == b.read_bytes()


def test_messy_report(tmp_path):
    out = tmp_path / "messy.html"
    code, stdout, stderr = run_cli(MESSY, "--date", RD, "--out", out)
    assert code == 0, stderr
    s = cli_summary(MESSY)
    assert vars(s.accounting) == MESSY_EXPECTED
    assert {m: sorted(l for d in ds for l in d.application.lines)
            for m, ds in s.stuck_by_manager().items()} == MESSY_STUCK
    reasons = {}
    for d in s.needs_review():
        for r in d.reasons:
            reasons[r.value] = reasons.get(r.value, 0) + 1
    assert reasons == MESSY_REVIEW_REASONS
    assert s.ignored_columns == ["Source"] and s.blank_lines == 2
    assert stuck_counts(stdout) == {"total": 5, "by_manager": {"Dana Wu": 3, "Mike Torres": 2}}

    html = out.read_text()
    assert "<script>alert(1)</script>" not in html                  # AC17
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    dana, mike = textareas(html)
    assert "Ana Ruiz" in dana and "Plumber" not in dana             # AC18 privacy
    assert "Mike" not in dana and "Dana" not in mike
    assert "nameless@example.com" in mike and "name missing" in mike


def cli_summary(path: Path):
    """The same pipeline cli.main runs, for asserting on structured results."""
    from stuck_report import ingest, resolve, rules
    rd = date.fromisoformat(RD)
    ing = ingest.read(path)
    return rules.summarize(ing, resolve.resolve(ing.rows, rd), rd, path.name)


def test_large_file_through_cli(tmp_path):                          # AC19
    data, exp = make_large.generate()
    export = tmp_path / "large.csv"
    export.write_bytes(data)
    out = tmp_path / "large.html"
    start = time.perf_counter()
    code, stdout, stderr = run_cli(export, "--date", RD, "--out", out)
    elapsed = time.perf_counter() - start
    assert code == 0, stderr
    assert elapsed < 10, f"took {elapsed:.1f}s"
    e = exp if isinstance(exp, dict) else vars(exp)
    assert f"{e['input_rows']} rows read: {e['duplicates_removed']} duplicate(s) removed, " \
           f"{e['applications']} applications." in stdout
    assert stuck_counts(stdout) == {"total": e["stuck"], "by_manager": e["stuck_by_manager"]}
    assert (f"Needs review: {e['needs_review']}   On track: {e['on_track']}   "
            f"Rejected: {e['rejected']}") in stdout


def test_empty_file(tmp_path):                                      # AC15
    export = tmp_path / "empty.csv"
    export.write_bytes(b"")
    out = tmp_path / "r.html"
    code, stdout, _ = run_cli(export, "--date", RD, "--out", out)
    assert code == 0
    assert "This export contains no applicants." in stdout
    assert "This export contains no applicants." in out.read_text()


# --- defaults ---------------------------------------------------------------

def test_default_date_and_output_location(tmp_path):                # AC8
    shutil.copy(SAMPLE, tmp_path / "export.csv")
    code, stdout, _ = run_cli("export.csv", cwd=tmp_path)
    assert code == 0
    today = date.today().isoformat()
    out = tmp_path / "reports" / f"stuck-candidates-{today}.html"
    assert out.is_file()
    assert f"Report date: {today}" in stdout
    assert today in out.read_text()


def test_out_may_be_a_folder(tmp_path):
    code, _, _ = run_cli(SAMPLE, "--date", RD, "--out", tmp_path)
    assert code == 0
    assert (tmp_path / f"stuck-candidates-{RD}.html").is_file()


def test_bad_date_option():
    code, _, stderr = run_cli(SAMPLE, "--date", "01/12/2026")
    assert code == 2 and "YYYY-MM-DD" in stderr


# --- failed runs never leave a report that looks current --------------------

def test_failed_run_keeps_earlier_report_unchanged(tmp_path):
    out = tmp_path / "r.html"
    assert run_cli(SAMPLE, "--date", "2026-11-24", "--out", out)[0] == 0
    before = out.read_bytes()
    broken = tmp_path / "broken.csv"
    broken.write_bytes(SAMPLE.read_bytes() + b'Ann,"unclosed,x,y,z,Offer Sent,2026-11-30,\r\n')
    code, stdout, stderr = run_cli(broken, "--date", RD, "--out", out)
    assert code == 2
    assert "never closed" in stderr
    assert "No new report was generated." in stderr
    assert f"The existing report at {out} (report date 2026-11-24) is unchanged" in stderr
    assert out.read_bytes() == before                               # preserved, byte for byte
    assert sorted(p.name for p in tmp_path.iterdir()) == ["broken.csv", "r.html"]  # no temp files
    assert stdout == ""


def test_failed_run_without_earlier_report_says_no_report(tmp_path):
    broken = tmp_path / "broken.csv"
    broken.write_bytes(b"\x00")
    code, _, stderr = run_cli(broken, "--date", RD, "--out", tmp_path / "r.html")
    assert code == 2
    assert "No new report was generated." in stderr and "existing report" not in stderr


@pytest.mark.parametrize("content, message", [
    (b"Candidate Name,Email,Job Title,Hiring Manager,Status Date\r\nA,a@x.com,J,M,2026-11-30\r\n", '"Status"'),
    (b"\x00\x01binary", "binary"),
    ("Name,Email\r\nJosé,j@x.com\r\n".encode("latin-1"), "UTF-8"),
])
def test_unusable_file_writes_nothing(tmp_path, content, message):
    export = tmp_path / "bad.csv"
    export.write_bytes(content)
    out = tmp_path / "r.html"
    code, _, stderr = run_cli(export, "--date", RD, "--out", out)
    assert code == 2 and message in stderr
    assert not out.exists()
    assert list(tmp_path.iterdir()) == [export]                     # no temp files left


def test_missing_export_file(tmp_path):
    code, _, stderr = run_cli(tmp_path / "nope.csv", "--date", RD, "--out", tmp_path / "r.html")
    assert code == 2 and "Error:" in stderr


def test_internal_error_keeps_earlier_report_and_exits_1(tmp_path, monkeypatch, capsys):
    out = tmp_path / "r.html"
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 0

    def boom(*a, **k):
        raise RuntimeError("simulated bug")
    monkeypatch.setattr(cli.rules, "summarize", boom)
    before = out.read_bytes()
    capsys.readouterr()
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 1
    err = capsys.readouterr().err
    assert "problem in the tool" in err
    assert "No new report was generated." in err and "is unchanged" in err
    assert out.read_bytes() == before


# --- never overwrite the input or someone else's file -------------------------

def test_refuses_to_write_over_the_export(tmp_path):
    export = tmp_path / "export.csv"
    shutil.copy(SAMPLE, export)
    before = sha(export)
    code, _, stderr = run_cli(export, "--date", RD, "--out", export)
    assert code == 2 and ".html" in stderr
    assert sha(export) == before


def test_refuses_same_file_even_with_html_name(tmp_path):
    export = tmp_path / "export.html"                # an export saved with an odd name
    shutil.copy(SAMPLE, export)
    before = sha(export)
    code, _, stderr = run_cli(export, "--date", RD, "--out", tmp_path / "." / "export.html")
    assert code == 2 and "export file itself" in stderr
    assert sha(export) == before


def test_never_overwrites_a_file_it_did_not_make(tmp_path):
    # Was test_refuses_to_overwrite_a_file_it_did_not_make (exit 2). Now nothing
    # is ever overwritten, so the report is saved under a free numbered name.
    other = tmp_path / "notes.html"
    other.write_text("<html>my own notes</html>")
    code, stdout, stderr = run_cli(SAMPLE, "--date", RD, "--out", other)
    assert code == 0, stderr
    assert other.read_text() == "<html>my own notes</html>"
    renamed = tmp_path / "notes (2).html"
    assert report.REPORT_MARKER in renamed.read_text()
    assert (f"{other} already exists, so this report was saved as {renamed} instead."
            in stdout)
    assert f"Report written: {renamed}" in stdout


def test_failed_run_never_touches_a_file_it_did_not_make(tmp_path):
    other = tmp_path / "notes.html"
    other.write_text("<html>my own notes</html>")
    broken = tmp_path / "broken.csv"
    broken.write_bytes(b"\x00")
    code, _, _ = run_cli(broken, "--date", RD, "--out", other)
    assert code == 2
    assert other.read_text() == "<html>my own notes</html>"


def test_running_twice_keeps_the_first_report(tmp_path):
    # Was test_replaces_its_own_earlier_report: earlier reports are no longer replaced.
    out = tmp_path / "r.html"
    assert run_cli(SAMPLE, "--date", "2026-11-30", "--out", out)[0] == 0
    first = out.read_bytes()
    code, stdout, _ = run_cli(SAMPLE, "--date", RD, "--out", out)
    assert code == 0
    assert out.read_bytes() == first
    second = tmp_path / "r (2).html"
    assert RD in second.read_text()
    assert f"so this report was saved as {second}" in stdout
    assert run_cli(SAMPLE, "--date", RD, "--out", out)[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r (2).html", "r (3).html", "r.html"]


def test_default_name_taken_twice_over(tmp_path):
    name = f"stuck-candidates-{RD}"
    assert run_cli(SAMPLE, "--date", RD, "--out", tmp_path)[0] == 0
    assert run_cli(SAMPLE, "--date", RD, "--out", tmp_path)[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{name} (2).html", f"{name}.html"]


# --- the output path is never overwritten, even if it appears mid-run -------

UNRELATED = b"<html>someone else's file, created while the report was running</html>"


def only_reports(folder: Path) -> list[str]:
    """All names in folder; fails if a temp file was left behind."""
    names = sorted(p.name for p in folder.iterdir())
    assert not [n for n in names if n.endswith(".tmp") or n.startswith(".stuck-report-")]
    return names


def test_file_appearing_during_processing_is_not_overwritten(tmp_path, monkeypatch, capsys):
    out = tmp_path / "r.html"
    real_read = cli.ingest.read

    def read_and_meanwhile_create(path):
        result = real_read(path)
        out.write_bytes(UNRELATED)                   # someone saves a file there now
        return result
    monkeypatch.setattr(cli.ingest, "read", read_and_meanwhile_create)
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 0
    stdout = capsys.readouterr().out
    assert out.read_bytes() == UNRELATED
    renamed = tmp_path / "r (2).html"
    assert report.REPORT_MARKER in renamed.read_text()
    assert f"{out} already exists, so this report was saved as {renamed} instead." in stdout
    assert only_reports(tmp_path) == ["r (2).html", "r.html"]


def test_file_appearing_at_the_final_step_is_not_overwritten(tmp_path, monkeypatch, capsys):
    out = tmp_path / "r.html"
    real_link = os.link
    calls = []

    def link_after_someone_else(src, dst, *a, **k):
        calls.append(Path(dst).name)
        assert Path(src).is_file()                   # temp file already written in full
        if Path(dst) == out:
            out.write_bytes(UNRELATED)               # target appears just before publishing
        return real_link(src, dst, *a, **k)
    monkeypatch.setattr(cli.os, "link", link_after_someone_else)
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 0
    assert calls == ["r.html", "r (2).html"]
    assert out.read_bytes() == UNRELATED
    assert "saved as" in capsys.readouterr().out
    assert only_reports(tmp_path) == ["r (2).html", "r.html"]


@pytest.mark.parametrize("err", [errno.ENOTSUP, errno.EPERM, errno.EXDEV])
def test_fails_cleanly_where_hard_links_are_not_supported(tmp_path, monkeypatch, capsys, err):
    """No fallback: without atomic publication the run fails, publishes
    nothing, leaves no partial file and touches no existing file."""
    def no_links(*a, **k):
        raise OSError(err, os.strerror(err))
    monkeypatch.setattr(cli.os, "link", no_links)
    out = tmp_path / "r.html"
    earlier = tmp_path / "r (2).html"
    out.write_bytes(UNRELATED)
    earlier.write_bytes(UNRELATED)
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 2
    err_text = capsys.readouterr().err
    assert "can't save the report safely" in err_text and "nothing was saved there" in err_text
    assert "No new report was generated." in err_text and "Traceback" not in err_text
    assert out.read_bytes() == UNRELATED and earlier.read_bytes() == UNRELATED
    assert only_reports(tmp_path) == ["r (2).html", "r.html"]   # nothing new, no temp file


def test_no_exclusive_create_fallback_exists():
    src = Path(cli.__file__).read_text()
    assert "O_EXCL" not in src and "_create_exclusively" not in src


def test_temp_cleanup_failure_after_success_is_a_warning_not_a_failure(tmp_path, monkeypatch, capsys):
    real_unlink = os.unlink
    def unlink_fails_for_temp(path, *a, **k):
        if Path(path).name.startswith(".stuck-report-"):
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_unlink(path, *a, **k)
    monkeypatch.setattr(cli.os, "unlink", unlink_fails_for_temp)
    out = tmp_path / "r.html"
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 0
    captured = capsys.readouterr()
    assert f"Report written: {out}" in captured.out
    assert report.REPORT_MARKER in out.read_text()
    assert "Warning: the report was saved, but a temporary file could not be removed" in captured.err
    assert "No new report" not in captured.err and "could not be saved" not in captured.err
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith(".stuck-report-")]
    assert len(leftovers) == 1 and leftovers[0].name in captured.err


def test_temp_cleanup_failure_after_failed_publish_keeps_the_real_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.os, "link", lambda *a, **k: (_ for _ in ()).throw(
        OSError(errno.ENOTSUP, "Operation not supported")))
    real_unlink = os.unlink
    def unlink_fails_for_temp(path, *a, **k):
        if Path(path).name.startswith(".stuck-report-"):
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_unlink(path, *a, **k)
    monkeypatch.setattr(cli.os, "unlink", unlink_fails_for_temp)
    out = tmp_path / "r.html"
    assert cli.main([str(SAMPLE), "--date", RD, "--out", str(out)]) == 2
    err_text = capsys.readouterr().err
    assert "can't save the report safely" in err_text
    assert "temporary file could not be removed" in err_text
    assert "No new report was generated." in err_text
    assert not out.exists()


def test_no_temp_files_after_success_or_failure(tmp_path):
    out_dir = tmp_path / "out"
    assert run_cli(SAMPLE, "--date", RD, "--out", out_dir / "r.html")[0] == 0
    broken = tmp_path / "broken.csv"
    broken.write_bytes(b"\x00")
    assert run_cli(broken, "--date", RD, "--out", out_dir / "r.html")[0] == 2
    assert only_reports(out_dir) == ["r.html"]


# --- filesystem problems give a message, never a traceback ------------------

def test_symlink_loop_at_out(tmp_path):
    """Either outcome is safe, and which one happens depends on the Python
    version: 3.12's Path.resolve() raises for a loop, so the run stops with a
    plain error (exit 2); 3.13's doesn't, so the final save finds the name taken
    and the report goes to a numbered name (exit 0). Both must leave the
    symlink untouched, overwrite nothing and show no traceback."""
    loop = tmp_path / "loop.html"
    loop.symlink_to(loop)
    bystander = tmp_path / "notes.html"
    bystander.write_bytes(UNRELATED)
    code, stdout, stderr = run_cli(SAMPLE, "--date", RD, "--out", loop)

    assert "Traceback" not in stdout + stderr
    assert loop.is_symlink() and os.readlink(loop) == str(loop)    # symlink untouched
    assert bystander.read_bytes() == UNRELATED                      # nothing else touched
    if code == 2:                                                   # stopped with a plain error
        assert "Error:" in stderr
        assert only_reports(tmp_path) == ["loop.html", "notes.html"]
    else:                                                           # saved under a new name
        assert code == 0
        renamed = tmp_path / "loop (2).html"
        assert f"{loop} already exists, so this report was saved as {renamed}" in stdout
        assert report.REPORT_MARKER in renamed.read_text()
        assert only_reports(tmp_path) == ["loop (2).html", "loop.html", "notes.html"]


def test_export_is_a_folder(tmp_path):
    code, _, stderr = run_cli(tmp_path, "--date", RD, "--out", tmp_path / "r.html", timeout=20)
    assert code == 2 and "is a folder" in stderr and "Traceback" not in stderr
    assert not (tmp_path / "r.html").exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes not available")
def test_export_is_a_named_pipe(tmp_path):
    fifo = tmp_path / "export.csv"
    os.mkfifo(fifo)
    code, _, stderr = run_cli(fifo, "--date", RD, "--out", tmp_path / "r.html", timeout=20)
    assert code == 2 and "not a regular file" in stderr and "Traceback" not in stderr
    assert only_reports(tmp_path) == ["export.csv"]


def test_unwritable_output_location(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)                              # read + execute, no write
    try:
        code, _, stderr = run_cli(SAMPLE, "--date", RD, "--out", locked / "r.html")
    finally:
        locked.chmod(0o700)
    assert code == 2
    assert "could not be saved" in stderr and "problem in the tool" not in stderr
    assert list(locked.iterdir()) == []
