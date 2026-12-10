"""Independent review probes. Writes only into this temporary audit directory."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
from datetime import date, timedelta

ROOT = Path("/Users/arpanmahapatra/Desktop/discovered-exercise")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from stuck_report import ingest, resolve, rules, report

PYTHON = ROOT / ".venv/bin/python"
RD = date(2026, 12, 1)
HEADER = ["Candidate Name", "Email", "Job Title", "Hiring Manager", "Status", "Status Date"]
BASE = ["Alex Smith", "alex@example.com", "Plumber", "Dana Wu", "Assessment Completed", "2026-11-20"]
RESULTS = []


def record(name, **details):
    RESULTS.append(dict(name=name, **details))
    print(json.dumps(RESULTS[-1]), flush=True)


def csv_data(rows, header=HEADER):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def pipeline(data, source="probe.csv", rd=RD):
    ing = ingest.parse_bytes(data)
    resolved = resolve.resolve(ing.rows, rd)
    return rules.summarize(ing, resolved, rd, source)


def write_case(name, data):
    p = HERE / (name + ".csv")
    p.write_bytes(data)
    return p


def run_cli(src, out, rd="2026-12-01", timeout=20):
    started = time.perf_counter()
    p = subprocess.run(
        [str(PYTHON), "-B", "-m", "stuck_report", str(src), "--date", rd, "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    return dict(code=p.returncode, stdout=p.stdout.strip(), stderr=p.stderr.strip(),
                seconds=round(time.perf_counter()-started, 4))


def main():
    record("sample", **run_cli(ROOT/"data/sample.csv", HERE/"sample.html"))

    # 12 rows per block, with expected outcomes planned independently:
    # A conflict, one on-track, one rejected, six other review apps,
    # one stuck app + its score-only duplicate. Ten applications per block.
    many = []
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    for block in range(1000):
        def r(idx, **changes):
            v = dict(name='José, "Alex"\nSmith', email=f"b{block}-{idx}@example.com",
                     job="Service, Repair", manager=f"Manager {block%6}",
                     status="Assessment Completed", day="2026-11-28", score="70")
            v.update(changes)
            return [v[k] for k in ("name","email","job","manager","status","day","score")]
        many.extend([
            r(0), r(1,status="Interview Requested",day="28 Nov 2026"),
            r(2,status="Hired",manager="",day=""),
            r(3,status="Rejected",manager="",day="not a date"),
            r(4,email=""), r(5,job=""), r(6,manager=""),
            r(7,day="12/02/2026"), r(8,day=""),
            r(9,status="Offer Sent",day="11/23/2026"),
            r(9,status="Offer Sent",day="11/23/2026",score="99"),
            r(0,status="Interview Requested"),
        ])
    data = csv_data(many, HEADER+["Assessment Score"])
    src = write_case("independent-12k", data)
    s = pipeline(data)
    expected = dict(input_rows=12000, duplicates_removed=1000, rows_in_applications=11000,
                    applications=10000, stuck=1000, on_track=1000, rejected=1000, needs_review=7000)
    record("independent_12k_counts", actual=vars(s.accounting), expected=expected,
           passed=vars(s.accounting)==expected)
    result = run_cli(src, HERE/"independent-12k.html")
    record("independent_12k_cli", **result, html_bytes=(HERE/"independent-12k.html").stat().st_size)
    del s, data, many

    # All status thresholds across leap/year/month boundaries, in all formats.
    bounds = {"Assessment Completed":2,"Interview Requested":3,"New candidate":7,
              "Send Assessment":7,"Interview Scheduled":7,"Offer Sent":7}
    checks = 0
    for rd in (date(2024,3,1), date(2026,1,1), date(2026,12,1), date(2000,3,1)):
        for status, bound in bounds.items():
            for age in (-1,0,bound-1,bound,bound+1,31,366):
                dt = rd-timedelta(days=age)
                formats = (dt.isoformat(),f"{dt.day} {months[dt.month-1]} {dt.year:04d}",
                           f"{dt.month}/{dt.day}/{dt.year:04d}")
                for raw in formats:
                    row = BASE.copy()
                    row[4:6] = [status,raw]
                    d = pipeline(csv_data([row]),rd=rd).decisions[0]
                    want = "needs_review" if age<0 else "stuck" if age>bound else "on_track"
                    assert d.outcome.value == want, (rd,status,age,raw,d.outcome,want)
                    assert d.days_in_status == (None if age<0 else age)
                    checks += 1
    record("independent_date_boundaries", checks=checks, passed=True)

    # Byte-for-byte CSV value preservation under valid quoting and line endings.
    rng = random.Random(572)
    atom = ["text","O'Brien",'a"b',"a,b","<>&\"'", "é漢字", "a\nb", "a\rb",
            "a\r\nb","a\u2028b","   ","\t","\u00a0"]
    fuzz_checks = 0
    for i in range(200):
        original = [[rng.choice(atom) for _ in range(6)] for _ in range(rng.randrange(1,12))]
        ing = ingest.parse_bytes(csv_data(original))
        got = [[r.name,r.email,r.job_title,r.manager,r.status,r.status_date] for r in ing.rows]
        assert got == original
        assert all(r.readable for r in ing.rows)
        fuzz_checks += len(original)
    record("valid_csv_roundtrip", files=200, data_rows=fuzz_checks, passed=True)

    # A conflict with several independently visible problems.
    a, b = BASE.copy(), BASE.copy()
    a[3], a[5] = "", "impossible"
    b[4], b[5] = "Hired", ""
    src = write_case("conflict-hidden-problems", csv_data([a,b]))
    s = pipeline(src.read_bytes())
    record("conflict_hidden_problems",
           reasons=[r.value for r in s.decisions[0].reasons],
           manager_values=[r.manager for r in s.decisions[0].application.rows],
           date_values=[r.status_date for r in s.decisions[0].application.rows])
    record("conflict_hidden_problems_cli", **run_cli(src,HERE/"conflict-hidden-problems.html"))

    # Duplicate ignored headers silently drop second column and its differences.
    hdr = HEADER+["Notes","Notes","Assessment Score","Assessment Score"]
    src = write_case("duplicate-extra-headers",
                     csv_data([BASE+["same","FIRST_SECRET","10","85"],
                               BASE+["same","SECOND_SECRET","10","99"]], hdr))
    ing = ingest.read(src)
    s = pipeline(src.read_bytes())
    page = report.render(s)
    (HERE/"duplicate-extra-headers.html").write_text(page)
    record("duplicate_extra_headers",
           extras=[r.extras for r in ing.rows],
           differing=s.duplicates[0].differing,
           second_column_values_in_report=any(x in page for x in ("FIRST_SECRET","SECOND_SECRET")))

    # An ignored column changes a valid file into an error at csv's hidden field cap.
    for n in (131072,131073):
        src = write_case(f"ignored-notes-{n}",csv_data([BASE+["x"*n]],HEADER+["Notes"]))
        record(f"ignored_column_length_{n}",**run_cli(src,HERE/f"ignored-notes-{n}.html"))

    # Header reorder should not alter output, including ignored-column warnings.
    hdr = HEADER+["First extra","Second extra"]
    data = csv_data([BASE+["a","b"],BASE+["c","d"]],hdr)
    order = list(reversed(range(8)))
    shuffled = csv_data([[r[i] for i in order] for r in (BASE+["a","b"],BASE+["c","d"])],
                        [hdr[i] for i in order])
    page1,page2 = report.render(pipeline(data)),report.render(pipeline(shuffled))
    record("column_shuffle", counts_equal=vars(pipeline(data).accounting)==vars(pipeline(shuffled).accounting),
           html_identical=page1==page2)

    # Two unrelated applicants with identical names/jobs are indistinguishable in mail.
    a,b = BASE.copy(),BASE.copy()
    b[1] = "other.alex@example.com"
    src=write_case("same-name",csv_data([a,b]))
    record("same_name_cli",**run_cli(src,HERE/"same-name.html"))

    # Strict-mode csv still tolerates quotes embedded in an unquoted field.
    malformed = b'Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date\nAlex,alex@example.com,Plumber,Dana Wu,Assessment Completed,2026-11-20"junk\n'
    src = write_case("unquoted-misplaced-quote", malformed)
    record("unquoted_misplaced_quote",**run_cli(src,HERE/"unquoted-misplaced-quote.html"))

    # Existing path is checked before input is read. Block on a FIFO to demonstrate
    # another ordinary file appearing after that check is overwritten.
    fifo = HERE/"race-input.csv"
    fifo.unlink(missing_ok=True)
    os.mkfifo(fifo)
    target = HERE/"race-existing-notes.html"
    target.unlink(missing_ok=True)
    proc = subprocess.Popen(
        [str(PYTHON),"-B","-m","stuck_report",str(fifo),"--date","2026-12-01","--out",str(target)],
        cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"))
    fd = None
    try:
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            try:
                fd=os.open(fifo,os.O_WRONLY|os.O_NONBLOCK)
                break
            except OSError:
                time.sleep(.01)
        assert fd is not None,"CLI never opened FIFO"
        original=b"<html>Unrelated notes that must be preserved.</html>"
        target.write_bytes(original)
        os.write(fd,csv_data([BASE]))
        os.close(fd)
        fd=None
        stdout,stderr=proc.communicate(timeout=5)
        record("output_race",code=proc.returncode,stdout=stdout.strip(),stderr=stderr.strip(),
               unrelated_file_preserved=target.read_bytes()==original)
    finally:
        if fd is not None: os.close(fd)
        if proc.poll() is None: proc.kill();proc.communicate()

    # A cyclic symlink reaches Path.resolve outside main's protected block.
    target=HERE/"loop.html"
    target.unlink(missing_ok=True)
    target.symlink_to(target.name)
    record("symlink_loop",**run_cli(ROOT/"data/sample.csv",target))

    # Successful generation must not leak other managers' data into copied mail.
    payloads=[
        "</textarea><script>window.__pwned=1</script>",
        "<img src='https://example.invalid/leak' onerror='window.__pwned=2'>",
        "&lt;/textarea&gt; &#x3C;script&#x3E; ' \"",
    ]
    rows=[]
    for i,payload in enumerate(payloads):
        r=BASE.copy()
        r[0]=payload
        r[1]=f"candidate-{i}@example.com"
        r[2]=f"Job {i} "+payload
        r[3]="Dana Wu"
        rows.append(r)
    r=BASE.copy()
    r[0],r[1],r[2],r[3]="MIKE_ONLY_CANDIDATE","candidate-0@example.com","MIKE_ONLY_JOB","Mike Torres"
    rows.append(r)
    # Also exercise escaped review data and duplicate notices/unknown headers.
    r=BASE.copy()
    r[0],r[1],r[3],r[4]="REVIEW_ONLY_CANDIDATE","review@example.com","",payloads[0]
    rows.append(r)
    src=write_case("browser-payloads",csv_data(rows))
    record("browser_payloads_cli",**run_cli(src,HERE/"browser-payloads.html"))

    # Missing job titles should not establish that several different jobs exist.
    r=BASE.copy()
    r[2]=""
    src=write_case("repeated-missing-job",csv_data([r,r]))
    s=pipeline(src.read_bytes())
    page=report.render(s)
    (HERE/"repeated-missing-job.html").write_text(page)
    record("missing_job_multi_job_claim",applications=s.accounting.applications,
           claims_multiple_jobs="1 candidate applied for more than one job" in page)

    (HERE/"results.json").write_text(json.dumps(RESULTS,indent=2))


if __name__=="__main__":
    main()
