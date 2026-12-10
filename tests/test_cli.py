"""End-to-end tests through the command line (python -m stuck_report)."""

import hashlib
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


def run_cli(*args, cwd=ROOT):
    """Run the real command in a subprocess, as the office manager would."""
    proc = subprocess.run([sys.executable, "-m", "stuck_report", *map(str, args)],
                          cwd=cwd, capture_output=True, text=True,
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


def test_refuses_to_overwrite_a_file_it_did_not_make(tmp_path):
    other = tmp_path / "notes.html"
    other.write_text("<html>my own notes</html>")
    code, _, stderr = run_cli(SAMPLE, "--date", RD, "--out", other)
    assert code == 2 and "not made by this tool" in stderr
    assert other.read_text() == "<html>my own notes</html>"


def test_failed_run_never_touches_a_file_it_did_not_make(tmp_path):
    other = tmp_path / "notes.html"
    other.write_text("<html>my own notes</html>")
    broken = tmp_path / "broken.csv"
    broken.write_bytes(b"\x00")
    code, _, _ = run_cli(broken, "--date", RD, "--out", other)
    assert code == 2
    assert other.read_text() == "<html>my own notes</html>"


def test_replaces_its_own_earlier_report(tmp_path):
    out = tmp_path / "r.html"
    assert run_cli(SAMPLE, "--date", "2026-11-30", "--out", out)[0] == 0
    assert run_cli(SAMPLE, "--date", RD, "--out", out)[0] == 0
    assert RD in out.read_text()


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
