set -e
TIMEFORMAT='   [%Rs]'
echo "Environment: HOME=$HOME"; echo "PATH=$PATH"; echo "python3 -> $(command -v python3)"; env | grep -E '^(PYTHON|CONDA|VIRTUAL_ENV|PIP)' || echo "no PYTHON*/CONDA*/VIRTUAL_ENV/PIP* variables"
START=$(python3 -c 'import time;print(time.time())')
echo; echo "== Get the tool: extract the zip (as double-click does) and move it to Documents"
time { cd ~/Downloads && ditto -x -k stuck-report.zip . && mv stuck-report ~/Documents/; }
echo; echo "== Setup step 3: cd into the tool's folder"
cd ~/Documents/stuck-report && pwd && ls
echo; echo "== Setup step 4: python3 -m stuck_report --help"
time python3 -m stuck_report --help
echo; echo "== Sample run: python3 -m stuck_report data/sample.csv --date 2026-12-01"
time python3 -m stuck_report data/sample.csv --date 2026-12-01 | tee ~/sample-out.txt
P=$(sed -n 's/^Report written: //p' ~/sample-out.txt); echo "Printed path exists: $( [ -f "$P" ] && echo yes || echo NO ) ($P)"
END=$(python3 -c 'import time;print(time.time())')
python3 -c "print('== Total from extracting the zip to sample report: %.2fs' % ($END-$START))"
echo; echo "== Every-week step 3: python3 -m stuck_report ~/Downloads/applicants.csv  (report date = today)"
time python3 -m stuck_report ~/Downloads/applicants.csv
echo; echo "== Same again: README says the second report gets a number"
python3 -m stuck_report ~/Downloads/applicants.csv | head -2
echo; ls reports/
