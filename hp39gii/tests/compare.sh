#!/bin/bash
# Compare the Rust core with the Unicorn reference harness, instruction by instruction (register state before each
# instruction).  Needs a Python venv with `unicorn`, and HVMI=<path to hvmi.bin> (python3 -I tools/sbextract.py FIRMWARE.SB DIR).
# Unicorn does not report every instruction (it skips some after hooked calls); the filter removes the known cases.
set -e
cd "$(dirname "$0")/.."
: "${HVMI:?set HVMI to the extracted hvmi.bin}"
N=${1:-3000000}
(cd core && cargo build --release -q)
python3 tools/harness/run.py "$HVMI" --max $((N * 2)) --lenient --itrace $N 2>&1 | grep '^I ' > /tmp/py_it.txt
core/target/release/run39 "$HVMI" --itrace $N | grep '^I ' > /tmp/rs_it.txt
python3 -I tests/filter_trace.py "$HVMI" < /tmp/py_it.txt > /tmp/py_f.txt
python3 -I tests/filter_trace.py "$HVMI" < /tmp/rs_it.txt > /tmp/rs_f.txt
echo "differing lines: $(diff /tmp/py_f.txt /tmp/rs_f.txt | grep -c '^[<>]')"
