"""Bounded stress test: no 12k high-fan-out run, to avoid exhausting the laptop."""
import csv
import io
import json
import resource
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0,"/Users/arpanmahapatra/Desktop/discovered-exercise")
from stuck_report import ingest, resolve, rules, report

n=int(sys.argv[1])
buf=io.StringIO()
writer=csv.writer(buf)
writer.writerow(["Candidate Name","Email","Job Title","Hiring Manager","Status","Status Date"])
for _ in range(n):
    writer.writerow(["Alex Smith","alex@example.com","","Dana Wu","Assessment Completed","2026-11-20"])
data=buf.getvalue().encode()
t=time.perf_counter()
ing=ingest.parse_bytes(data)
res=resolve.resolve(ing.rows,date(2026,12,1))
s=rules.summarize(ing,res,date(2026,12,1),"stress.csv")
notice_chars=sum(len(n.message) for d in s.decisions for n in d.notices)
summary_seconds=time.perf_counter()-t
t=time.perf_counter()
page=report.render(s)
result=dict(rows=n,input_bytes=len(data),notice_chars=notice_chars,
            summary_seconds=round(summary_seconds,3),render_seconds=round(time.perf_counter()-t,3),
            html_bytes=len(page.encode()),peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
Path(__file__).with_name(f"stress-{n}.json").write_text(json.dumps(result,indent=2))
print(json.dumps(result))
