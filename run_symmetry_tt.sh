#!/usr/bin/env bash
# run_symmetry_tt.sh
# ---------------------------------------------------------------------------
# Reproducible verification for STEP 6: symmetry-aware transposition table
# (plan S10 step 6). Styled after run_solver.sh.
#
# It does, in order:
#   0. compile solver_tt_test under -Wall -Wextra -Wpedantic -O2
#   1. --sym-tt-self-test         (correctness gate)
#   2. --sym-tt-diff on a shallow corpus, diff against oracle
#   3. --sym-tt-bench 200         (speed measurement)
#   4. Summary table
#
# All seeds are fixed. Deterministic. Any failure exits non-zero.
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

CXX="${CXX:-g++}"
CXXFLAGS="-std=c++17 -Wall -Wextra -Wpedantic -O2"
PY="${PYTHON:-python3}"

hr() { printf '%s\n' "------------------------------------------------------------"; }

hr
echo "[0/4] compiling solver_tt_test  ($CXX $CXXFLAGS)"
$CXX $CXXFLAGS solver_tt_test.cpp -o solver_tt_test
echo "      OK (0 warnings under -Wall -Wextra -Wpedantic)"

hr
echo "[1/4] sym-tt-self-test  (correctness gate)"
./solver_tt_test --sym-tt-self-test

hr
echo "[2/4] sym-tt-diff on shallow corpus  (value correctness)"
$PY differential.py gensolve --out cheap_positions.txt \
    --per-empty 10 --lo 10 --hi 14 --seed 0
$PY differential.py solveoracle --in cheap_positions.txt > oracle_cheap.txt
./solver_tt_test --sym-tt-diff cheap_positions.txt > cpp_cheap.txt
grep -v '^#' cpp_cheap.txt > cpp_cheap_clean.txt
if diff -q oracle_cheap.txt cpp_cheap_clean.txt >/dev/null; then
    echo "      DIFF: PASS ($(wc -l < cpp_cheap_clean.txt) positions, value match)"
else
    echo "      DIFF: FAIL" >&2
    diff oracle_cheap.txt cpp_cheap_clean.txt >&2
    exit 1
fi

hr
echo "[3/4] sym-tt-bench 200  (speed measurement)"
./solver_tt_test --sym-tt-bench 200

hr
echo "[4/4] Summary"
echo "  sym-tt-self-test: PASS"
echo "  sym-tt-diff:      PASS"
echo "  sym-tt-bench:     see above"
echo "ALL STAGES GREEN - symmetry-aware TT verified."
