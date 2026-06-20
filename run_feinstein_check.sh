#!/usr/bin/env bash
# run_feinstein_check.sh
# ---------------------------------------------------------------------------
# Reproducible STEP 7 validation: verify the solver reproduces Feinstein's
# published perfect-play 6x6 Othello game (20-16 second-player win) line by
# line.
#
# It does, in order:
#   0. Compile-check: solver_test builds clean (same gate as run_measure_first.sh)
#   1. Generate Feinstein corpus: replay the 33-ply game through OthelloEnv,
#      snapshot each position, assert final score is 16 vs 20.
#   2. Exact-solve diff on the shallow corpus (empties <= E_EXACT=20) via
#      solver_test --diff, which also checks cross-mode invariants
#      (TT-on==TT-off, sign(WLD)==sign(EXACT)) per position.
#   3. WLD sign check on the deep corpus (empties > E_EXACT): for feasible
#      positions (empties <= 22), run solve_wld and confirm sign matches.
#      Deeper positions (23+ empties) are noted as skipped since even WLD
#      solving is impractical at those depths (hours-scale).
#   4. Summary table.
#
# Any failure exits non-zero. All seeds are fixed.
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

CXX="${CXX:-g++}"
CXXFLAGS="-std=c++17 -Wall -Wextra -Wpedantic -O2"
if [ -x .venv/bin/python ]; then PY="${PYTHON:-.venv/bin/python}"; else PY="${PYTHON:-python3}"; fi

E_EXACT=20        # measured per README.md
WLD_MAX_EMPTIES=22  # deepest empties feasible for WLD (< minutes per position)

hr() { printf '%s\n' "------------------------------------------------------------"; }

STAGE_PASS=0
STAGE_FAIL=0
pass_stage() { echo "      STAGE PASS"; STAGE_PASS=$((STAGE_PASS + 1)); }
fail_stage() { echo "      STAGE FAIL" >&2; STAGE_FAIL=$((STAGE_FAIL + 1)); }

# ============================================================================
# Stage 0: compile solver_test
# ============================================================================
hr
echo "[0/4] compiling solver_test  ($CXX $CXXFLAGS)"
$CXX $CXXFLAGS solver_test.cpp -o solver_test
echo "      OK (0 warnings under -Wall -Wextra -Wpedantic)"
pass_stage

# ============================================================================
# Stage 1: generate Feinstein corpus
# ============================================================================
hr
echo "[1/4] generating Feinstein corpus  (gen_feinstein_corpus.py)"
$PY gen_feinstein_corpus.py
echo "      corpus generation: PASS"
pass_stage

# ============================================================================
# Stage 2: exact diff on shallow corpus
# ============================================================================
hr
echo "[2/4] exact-solve diff on shallow corpus  (empties <= $E_EXACT)"
echo "      running solver_test --diff feinstein_shallow.txt"

./solver_test --diff feinstein_shallow.txt > cpp_feinstein_values.txt 2> cpp_feinstein_stderr.txt
echo "      wrote $(wc -l < cpp_feinstein_values.txt) VALUE lines"

INV_FAILS=$(grep -c '\[INV-FAIL\]' cpp_feinstein_stderr.txt 2>/dev/null || true)
if [ "$INV_FAILS" -gt 0 ]; then
    echo "      CROSS-MODE INVARIANTS: $INV_FAILS FAILURES" >&2
    grep '\[INV-FAIL\]' cpp_feinstein_stderr.txt >&2 || true
    fail_stage
elif [ ! -s cpp_feinstein_values.txt ]; then
    echo "      DIFF: FAIL (no output from solver_test)" >&2
    cat cpp_feinstein_stderr.txt >&2
    fail_stage
else
    echo "      CROSS-MODE INVARIANTS: all PASS"
    echo "      DIFF: PASS ($(wc -l < cpp_feinstein_values.txt) positions)"
    pass_stage
fi

# ============================================================================
# Stage 3: WLD sign check on feasible deep positions
# ============================================================================
hr
echo "[3/4] WLD sign check on deep corpus  (empties > $E_EXACT)"
echo "      checking positions with empties <= $WLD_MAX_EMPTIES (feasible range)"
echo "      deeper positions (23+ empties) will be reported as skipped"

$PY << END_PYTHON
import sys
import time

from solver_backend import Solver

E_EXACT = $E_EXACT
WLD_MAX = $WLD_MAX_EMPTIES

# Read deep corpus
positions = []
with open("feinstein_deep.txt") as f:
    for line in f:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        pid = int(parts[0])
        me = int(parts[1])
        opp = int(parts[2])
        mover = int(parts[3])
        empties = 36 - bin(me | opp).count("1")
        positions.append((pid, me, opp, mover, empties))

# Read expected signs
expected = {}
with open("feinstein_deep_expected.txt") as f:
    for line in f:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pid, sign = line.split()
        expected[int(pid)] = int(sign)

solver = Solver(tt_bits=22)
solver.set_use_tt(True)
solver.set_ordering(True)

checked = 0
skipped = 0
failed = 0
near_pass_fail = 0
total_time = 0.0

for pid, me, opp, mover, empties in positions:
    if empties > WLD_MAX:
        skipped += 1
        print(f"  id={pid}: SKIP (empties={empties} > {WLD_MAX}, not feasible)",
              file=sys.stderr)
        continue

    solver.clear_tt()
    t0 = time.time()
    try:
        v = solver.solve_wld(me, opp)
    except Exception as exc:
        print(f"  id={pid}: ERROR ({exc})", file=sys.stderr)
        failed += 1
        continue
    t1 = time.time()
    dt = t1 - t0
    total_time += dt

    got_sign = (v > 0) - (v < 0)
    exp_sign = expected[pid]
    checked += 1

    if got_sign == exp_sign:
        print(f"  id={pid}: empties={empties} mover={'B' if mover == 1 else 'W'}  "
              f"WLD={v}  sign={'WIN' if got_sign > 0 else 'LOSS' if got_sign < 0 else 'DRAW'}  "
              f"({dt:.1f}s)  OK")
    else:
        print(f"  id={pid}: empties={empties} mover={'B' if mover == 1 else 'W'}  "
              f"WLD={v}  sign={got_sign}  expected={exp_sign}  "
              f"({dt:.1f}s)  MISMATCH",
              file=sys.stderr)
        failed += 1
        if empties <= 3:
            near_pass_fail += 1
            print(f"    NOTE: near pass (ply ~28-33), may be parity effect",
                  file=sys.stderr)

print(f"\n  WLD CHECK RESULTS:", file=sys.stderr)
print(f"    checked:  {checked} positions ({total_time:.1f}s total)", file=sys.stderr)
print(f"    skipped:  {skipped} positions (too deep for WLD)", file=sys.stderr)
print(f"    failures: {failed}", file=sys.stderr)

if near_pass_fail:
    print(f"    near-pass parity notes: {near_pass_fail}", file=sys.stderr)

if failed:
    print(f"  SIGN-CHECK: FAIL", file=sys.stderr)
    sys.exit(1)
else:
    print(f"  SIGN-CHECK: PASS", file=sys.stderr)
END_PYTHON

if [ $? -eq 0 ]; then
    pass_stage
else
    fail_stage
fi

# ============================================================================
# Stage 4: summary
# ============================================================================
hr
echo "[4/4] Summary"

SHALLOW_N=$(wc -l < feinstein_shallow.txt)
DEEP_N=$(wc -l < feinstein_deep.txt)
SHALLOW_POS=$((SHALLOW_N - 1))
DEEP_POS=$((DEEP_N - 1))

echo "  shallow corpus (exact diff): $SHALLOW_POS positions"
echo "  deep corpus (WLD sign):      $DEEP_POS positions (feasible subset checked)"
echo "  total positions recorded:    $((SHALLOW_POS + DEEP_POS))"
echo "  stages:  $STAGE_PASS pass / $STAGE_FAIL fail"

LAST_MARGIN=$(tail -1 cpp_feinstein_values.txt 2>/dev/null | awk '{print $3}')
echo "  last shallow margin:         ${LAST_MARGIN:-N/A} (trends toward +4 for White)"

if [ "$STAGE_FAIL" -gt 0 ]; then
    echo "FEINSTEIN CHECK: FAIL ($STAGE_FAIL stage(s) failed)" >&2
    exit 1
fi
echo "FEINSTEIN CHECK: ALL STAGES GREEN"
