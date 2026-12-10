set -e
TIMEFORMAT='   [%Rs]'
cd ~/Documents && ditto -x -k "$ZIP" . && cd stuck-report
echo "fresh copy, no venv: $( [ -e .venv ] && echo 'VENV PRESENT' || echo ok )"
START=$(python3 -c 'import time;print(time.time())')
echo "== python3 -m venv .venv";                  time python3 -m venv .venv
echo "== source .venv/bin/activate";              source .venv/bin/activate; echo "   python -> $(command -v python)"
echo "== pip install -r requirements-dev.txt";    time pip install -q --no-cache-dir -r requirements-dev.txt
pip list 2>/dev/null | grep -i pytest
echo "== python -m pytest";                       time python -m pytest -q 2>&1 | tail -3
END=$(python3 -c 'import time;print(time.time())')
python3 -c "print('== Total test setup + run: %.1fs' % ($END-$START))"
