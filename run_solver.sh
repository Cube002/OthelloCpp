#!/usr/bin/env bash
# run_solver.sh
# ---------------------------------------------------------------------------
# Reproducible end-to-end verification for STEP 2 of the 6x6 Othello project:
# the alpha-beta WLD/EXACT solver + Zobrist transposition table + move ordering
# (plan §10 step 2; techniques 2,3,4,6). Analogous to step 1's run.sh.
#
# It does, in order:
#   0. compile solver_test under -Wall -Wextra -Wpedantic -O2 (must be clean)
#   1. --selftest                 : hardcoded tiny-endgame invariants  [bar (c)]
#   2. gensolve                   : build the differential corpus (deterministic)
#   3. solveoracle                : INDEPENDENT margins via minimax_agent.py
#   4. --diff                     : C++ EXACT margins (TT on)          [bar (a)]
#      + diff                     : byte-identical compare -> empty == PASS
#      (--diff also asserts, per position, the cheap C++ invariants     [bar (b)]
#       TT-on value == TT-off value AND sign(WLD) == sign(EXACT))
#   5. gensweep + --sweep         : measure-first node-rate sweep (§8)
#
# All seeds are fixed, so re-running reproduces identical corpora and values.
# Any failing stage aborts the script (set -e) with a non-zero exit code.
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

CXX="${CXX:-g++}"
CXXFLAGS="-std=c++17 -Wall -Wextra -Wpedantic -O2"
if [ -x .venv/bin/python ]; then PY="${PYTHON:-.venv/bin/python}"; else PY="${PYTHON:-python3}"; fi

# Deterministic knobs (override via env if desired).
PER_EMPTY="${PER_EMPTY:-25}"   # corpus positions per empties-bucket in the main band
GENSOLVE_SEED="${GENSOLVE_SEED:-0}"
GENSWEEP_SEED="${GENSWEEP_SEED:-1}"
SWEEP_EMPTIES="${SWEEP_EMPTIES:-10,12,14,16}"

hr() { printf '%s\n' "------------------------------------------------------------"; }

hr
echo "[0/5] compiling solver_test  ($CXX $CXXFLAGS)"
$CXX $CXXFLAGS solver_test.cpp -o solver_test
echo "      OK (0 warnings under -Wall -Wextra -Wpedantic)"

hr
echo "[1/5] hardcoded self-tests  [acceptance bar (c)]"
./solver_test --selftest

hr
echo "[2/5] building differential corpus  (gensolve, seed=$GENSOLVE_SEED, per-empty=$PER_EMPTY)"
$PY differential.py gensolve --out solve_positions.txt \
    --per-empty "$PER_EMPTY" --seed "$GENSOLVE_SEED"

hr
echo "[3/5] independent oracle margins  (minimax_agent.py, TT off)"
$PY differential.py solveoracle --in solve_positions.txt > py_values.txt
echo "      wrote $(wc -l < py_values.txt) oracle value lines"

hr
echo "[4/5] C++ EXACT margins (TT on) + in-process invariants  [bars (a),(b)]"
./solver_test --diff solve_positions.txt > cpp_values.txt
echo "      wrote $(wc -l < cpp_values.txt) solver value lines"
echo "      diff py_values.txt cpp_values.txt :"
if diff py_values.txt cpp_values.txt; then
    echo "      DIFFERENTIAL TEST: PASS ($(wc -l < cpp_values.txt) positions, empty diff)"
else
    echo "      DIFFERENTIAL TEST: FAIL" >&2
    exit 1
fi

hr
echo "[5/5] measure-first sweep  (§8: nodes, time, nodes/s, value)"
$PY differential.py gensweep --out sweep_positions.txt \
    --empties "$SWEEP_EMPTIES" --seed "$GENSWEEP_SEED"
./solver_test --sweep sweep_positions.txt

hr
echo "ALL STAGES GREEN — step 2 verified."
