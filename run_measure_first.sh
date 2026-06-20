#!/usr/bin/env bash
# run_measure_first.sh
# ---------------------------------------------------------------------------
# Reproducible MEASURE-FIRST run for STEP 3 of the 6x6 Othello project
# (plan §8 + §10.3). Built on the frozen step-1 core (bitboard6.hpp) and the
# frozen step-2 solver (solver.hpp); it only MEASURES them, it does not change
# them. Styled after step-2's run_solver.sh.
#
# It does, in order:
#   0. compile solver_test under -Wall -Wextra -Wpedantic -O2 (must be clean)
#   1. CORRECTNESS GATE before trusting any timing:
#        a) --selftest                         (hardcoded tiny-endgame invariants)
#        b) shallow sign-check                 (independent oracle vs C++ WLD):
#           gensweep a shallow band -> solveoracle margins -> C++ --sweep WLD
#           -> assert sign(oracle margin) == sign(C++ value) for every position.
#      A solver that has regressed must NOT have its (meaningless) speed measured.
#   2. MEASUREMENT sweep: gensweep a deeper band -> solver_test --sweep with
#      cold-TT timing repeats -> per-position exact/WLD nodes & time table.
#   3. ANALYSIS (differential.py project): worst-case exact-solve-TIME table per
#      empty count, E_exact at the assumed per-move limit, and a full-solve
#      node/time projection to the opening (32 empties).
#
# E_exact keys off the per-move time limit (plan §1 open-item 1 / R3), which is
# unconfirmed; the harness assumes TIME_LIMIT=15 s and PRINTS THE WHOLE TABLE,
# so once the real limit is confirmed E_exact is re-read off table [A] with no
# re-run (just rerun stage 3, or read it by eye).
#
# All seeds are fixed, so re-running reproduces identical corpora; only the
# wall-clock columns differ (machine-dependent). Any failing stage aborts the
# script (set -e) with a non-zero exit code.
#
# Tunable via env, e.g.:
#   SWEEP_EMPTIES="14,16,18,20,22,24" TIME_LIMIT=5 CORES=24 ./run_measure_first.sh
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

CXX="${CXX:-g++}"
CXXFLAGS="-std=c++17 -Wall -Wextra -Wpedantic -O2"
if [ -x .venv/bin/python ]; then PY="${PYTHON:-.venv/bin/python}"; else PY="${PYTHON:-python3}"; fi

# --- measurement band (deeper; brackets the E_exact crossover) -------------
SWEEP_EMPTIES="${SWEEP_EMPTIES:-10,12,14,16,18,20,22}"
SWEEP_PER_EMPTY="${SWEEP_PER_EMPTY:-4}"   # samples per empty count; worst-case over them
SWEEP_REPEATS="${SWEEP_REPEATS:-3}"       # cold-TT timing repeats; keep min time
GENSWEEP_SEED="${GENSWEEP_SEED:-0}"

# --- shallow sign-check band (cheap for the pure-Python oracle, <=14) ------
SIGN_EMPTIES="${SIGN_EMPTIES:-8,10,12,14}"
SIGN_PER_EMPTY="${SIGN_PER_EMPTY:-3}"
SIGN_SEED="${SIGN_SEED:-7}"

# --- analysis knobs (plan R3 / §7 / §8) ------------------------------------
TIME_LIMIT="${TIME_LIMIT:-15}"            # assumed per-move limit (seconds)
SAFETY="${SAFETY:-2}"                     # reserved under the limit (plan §7)
CORES="${CORES:-24}"                      # for the offline full-solve projection
PROJECT_TO="${PROJECT_TO:-30 32}"         # empty counts to project to (32 = opening)

hr() { printf '%s\n' "------------------------------------------------------------"; }

hr
echo "[0/3] compiling solver_test  ($CXX $CXXFLAGS)"
$CXX $CXXFLAGS solver_test.cpp -o solver_test
echo "      OK (0 warnings under -Wall -Wextra -Wpedantic)"

hr
echo "[1/3] correctness gate (before any timing is trusted)"
echo "  (a) hardcoded self-tests"
./solver_test --selftest

echo "  (b) shallow sign-check: independent oracle vs C++ WLD  (empties $SIGN_EMPTIES)"
$PY differential.py gensweep --out sign_positions.txt \
    --empties "$SIGN_EMPTIES" --per-empty "$SIGN_PER_EMPTY" --seed "$SIGN_SEED"
$PY differential.py solveoracle --in sign_positions.txt > sign_oracle.txt
./solver_test --sweep sign_positions.txt > sign_sweep.txt
# id -> sign(margin) from each side; the corpus is identical, so ids align.
awk '/VALUE/      {s=($3>0)-($3<0); print $1, s}' sign_oracle.txt | sort -n > sign_oracle_signs.txt
awk '$1 ~ /^[0-9]+$/{s=($8>0)-($8<0); print $1, s}' sign_sweep.txt  | sort -n > sign_cpp_signs.txt
if diff -q sign_oracle_signs.txt sign_cpp_signs.txt >/dev/null; then
    echo "      SIGN-CHECK: PASS ($(wc -l < sign_oracle_signs.txt) positions, sign(oracle)==sign(C++))"
else
    echo "      SIGN-CHECK: FAIL -- solver disagrees with the oracle; NOT measuring a broken solver." >&2
    diff sign_oracle_signs.txt sign_cpp_signs.txt >&2 || true
    exit 1
fi

hr
echo "[2/3] measurement sweep  (empties $SWEEP_EMPTIES, ${SWEEP_PER_EMPTY}/empty, ${SWEEP_REPEATS} cold-TT repeats)"
$PY differential.py gensweep --out sweep_measure_positions.txt \
    --empties "$SWEEP_EMPTIES" --per-empty "$SWEEP_PER_EMPTY" --seed "$GENSWEEP_SEED"
echo "      (deep empties can take a while per position -- this is the measurement)"
./solver_test --sweep sweep_measure_positions.txt "$SWEEP_REPEATS" | tee sweep_measure.txt

hr
echo "[3/3] analysis: worst-case-time table, E_exact, full-solve projection"
# shellcheck disable=SC2086
$PY differential.py project --in sweep_measure.txt \
    --limit "$TIME_LIMIT" --safety "$SAFETY" --cores "$CORES" \
    --project-to $PROJECT_TO

hr
echo "MEASURE-FIRST COMPLETE — see table [A] for E_exact at any per-move limit."
