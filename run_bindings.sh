#!/usr/bin/env bash
# run_bindings.sh
# ---------------------------------------------------------------------------
# Reproducible end-to-end verification for STEP 4 of the 6x6 Othello project:
# pybind11 bindings over the FROZEN solver + a pure-Python fallback + a
# try-import-with-fallback loader (plan §3, §3.1, §10 step 4). Styled after the
# step-2 run_solver.sh: set -euo pipefail, numbered [k/n] stages, hr separators,
# fixed seeds, env-overridable knobs.
#
# Stages (acceptance bars in brackets; the script exits non-zero on any miss):
#   [0/4] build      build_ext --inplace (or pip install -e .) — clean    [bar a]
#   [1/4] smoke      import othello_cpp; __backend__=="cpp"; hand-checked
#                    terminal/endgame margins through the binding          [bar a]
#   [2/4] cpp values gensolve -> solveoracle -> pybind_values -> diff      [bar b]
#                    + determinism re-checks (corpus & values reproduce)   [bar f]
#   [3/4] fallback   OTHELLO_FORCE_PYTHON=1: BACKEND=="python", warns once,
#                    cheap-subset (empties<=12) values == oracle        [bars c,d]
#   [4/4] regress    re-run the frozen step-2 regression (run_solver.sh)   [bar e]
#                    (RUN_MEASURE_FIRST=1 also re-runs step-3; off by default
#                     because its deep sweep is expensive)
#
# All seeds are fixed, so re-running reproduces identical corpora and values.
#
# --- building the native Windows .pyd (documented here so the build-both -----
#     strategy of plan §3.1 is recorded even though a WSL session only makes the
#     .so). On a Developer Command Prompt for VS, in the project dir:
#         cd OthelloCpp
#         .venv\Scripts\pip install pybind11
#         .venv\Scripts\python setup.py build_ext --inplace
#     setup.py already selects MSVC flags (/O2 /W3) on win32 and emits
#         othello_cpp.cp<ver>-win_amd64.pyd
#     solver_backend.py loads whichever of {.so, .pyd} the interpreter finds and
#     silently falls back to pure Python if neither is importable.
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

# Default to .venv if present, else system python3.
if [ -x .venv/bin/python ]; then
    PY="${PYTHON:-.venv/bin/python}"
else
    PY="${PYTHON:-python3}"
fi

# Deterministic knobs (override via env if desired). PER_EMPTY is lighter than
# run_solver.sh's 25: step 4 runs THREE pure-Python search passes (oracle,
# fallback, regression), so a smaller balanced corpus keeps the run to ~1 min
# while still covering every empty bucket 8-12 + near-terminal + edge cases.
# Raise it (e.g. PER_EMPTY=25) for a heavier differential.
PER_EMPTY="${PER_EMPTY:-8}"
GENSOLVE_SEED="${GENSOLVE_SEED:-0}"
CHEAP_CAP="${CHEAP_CAP:-12}"             # fallback cheap-subset empties ceiling
RUN_MEASURE_FIRST="${RUN_MEASURE_FIRST:-0}"

hr() { printf '%s\n' "------------------------------------------------------------"; }

# ---------------------------------------------------------------------------
hr
echo "[0/4] building othello_cpp extension  (setup.py build_ext --inplace)  [bar a]"
$PY -c "import pybind11" 2>/dev/null || {
    echo "      ERROR: pybind11 not importable in '$PY'." >&2
    echo "      Install it with:  uv pip install pybind11  (or set PYTHON to the venv python)" >&2
    exit 1
}
rm -f othello_cpp*.so othello_cpp*.pyd
# Capture the build log so we can assert it is WARNING-CLEAN (bar a). pybind11's
# own headers are not -Wpedantic-clean (variadic-macro), which is why setup.py
# compiles this TU under -Wall -Wextra only; our frozen headers stay -Wpedantic
# clean under run_solver.sh.
build_log="$(mktemp)"
if ! $PY setup.py build_ext --inplace > "$build_log" 2>&1; then
    echo "      BUILD FAILED:" >&2; cat "$build_log" >&2; rm -f "$build_log"; exit 1
fi
if grep -q ': warning:' "$build_log"; then
    echo "      BUILD NOT CLEAN — compiler warnings present:" >&2
    grep ': warning:' "$build_log" >&2; rm -f "$build_log"; exit 1
fi
rm -f "$build_log"
so="$(ls othello_cpp*.so othello_cpp*.pyd 2>/dev/null | head -1 || true)"
[ -n "$so" ] || { echo "      ERROR: no extension produced." >&2; exit 1; }
echo "      OK — built $so (clean under -Wall -Wextra)"

# ---------------------------------------------------------------------------
hr
echo "[1/4] smoke: import + hand-checked margins through the binding  [bar a]"
$PY - <<'PY'
import othello_cpp as oc
assert oc.__backend__ == "cpp", oc.__backend__
assert oc.CELLS == 36 and oc.PASS == 36, (oc.CELLS, oc.PASS)
FULL = (1 << 36) - 1
S = oc.Solver(20)

# 0-empty terminals (instant): all-me -> +36, all-opp -> -36.
assert S.solve_exact(FULL, 0) == 36,  S.solve_exact(FULL, 0)
assert S.solve_exact(0, FULL) == -36, S.solve_exact(0, FULL)

# 1-empty hand endgames (instant) — exercise flips/pass/terminal across the FFI:
#   #1 mover sweeps last cell           -> +36
#   #2 mover forced to pass, opp sweeps -> -36
me1 = 0
for c in range(31):
    me1 |= (1 << c)
opp1 = (1 << 31) | (1 << 32) | (1 << 33) | (1 << 34)
assert S.solve_exact(me1, opp1) == 36, S.solve_exact(me1, opp1)
opp2 = 0
for c in range(31):
    opp2 |= (1 << c)
me2 = (1 << 31) | (1 << 32) | (1 << 33) | (1 << 34)
assert S.solve_exact(me2, opp2) == -36, S.solve_exact(me2, opp2)
assert oc.legal_actions(me2, opp2) == [36], oc.legal_actions(me2, opp2)  # forced pass

# primitives sanity
me0  = (1 << 14) | (1 << 21)
opp0 = (1 << 15) | (1 << 20)
assert oc.legal_actions(me0, opp0) == [9, 16, 19, 26], oc.legal_actions(me0, opp0)
assert oc.count(FULL) == 36 and oc.is_terminal(FULL, 0)
print("      OK — backend=cpp; terminal & hand-endgame margins correct through binding")

# NOTE on the initial position. plan §0: perfect 6x6 play is a SECOND-player win,
# final 20-16 (a +4 margin for the second player; +4 from P2's frame, i.e. the
# initial root value is negative from P1's frame). We do NOT solve the 32-empty
# root live here: step 3 projects ~3.2 days single-thread for that exact solve,
# which is the whole reason the opening BOOK exists. Set OTHELLO_DEEP_SMOKE=1 to
# attempt it anyway (will run for days unless parallelised + symmetry-reduced).
import os
print("      NOTE: 6x6 root = 2nd-player win (20-16); not solved live "
      "(infeasible by design — see step-3 projection).")
if os.environ.get("OTHELLO_DEEP_SMOKE") == "1":
    print("      OTHELLO_DEEP_SMOKE=1 -> attempting the 32-empty root solve "
          "(this may take days; Ctrl-C to abort)...")
    # actual initial 6x6 position in the mover's (P1) frame.
    root_me  = (1 << (2 * 6 + 2)) | (1 << (3 * 6 + 3))
    root_opp = (1 << (2 * 6 + 3)) | (1 << (3 * 6 + 2))
    v = S.solve_exact(root_me, root_opp)
    assert v < 0, f"expected 2nd-player win (root value < 0 from P1's frame), got {v}"
    print(f"      DEEP SMOKE: root value = {v} (2nd-player win confirmed)")
PY

# ---------------------------------------------------------------------------
hr
echo "[2/4] C++-via-Python values == independent oracle  [bar b]  (+ determinism [bar f])"
echo "      (a) building solver corpus  (gensolve, seed=$GENSOLVE_SEED, per-empty=$PER_EMPTY)"
$PY differential.py gensolve --out solve_positions.txt \
    --per-empty "$PER_EMPTY" --seed "$GENSOLVE_SEED"
echo "      (b) independent oracle margins  (minimax_agent.py, TT off)"
$PY differential.py solveoracle --in solve_positions.txt > py_values.txt
echo "          wrote $(wc -l < py_values.txt) oracle value lines"
echo "      (c) binding margins  (pybind_values.py via solver_backend, cpp backend)"
$PY pybind_values.py --in solve_positions.txt > pybind_values.txt
echo "          wrote $(wc -l < pybind_values.txt) binding value lines"
if diff py_values.txt pybind_values.txt; then
    echo "      BINDING DIFFERENTIAL: PASS ($(wc -l < pybind_values.txt) positions, empty diff)  [bar b]"
else
    echo "      BINDING DIFFERENTIAL: FAIL" >&2
    exit 1
fi
# determinism (bar f): same seed reproduces the corpus byte-for-byte, and a
# second binding pass reproduces the same values.
$PY differential.py gensolve --out solve_positions_rerun.txt \
    --per-empty "$PER_EMPTY" --seed "$GENSOLVE_SEED" 2>/dev/null
$PY pybind_values.py --in solve_positions.txt > pybind_values_rerun.txt
if diff -q solve_positions.txt solve_positions_rerun.txt >/dev/null \
   && diff -q pybind_values.txt pybind_values_rerun.txt >/dev/null; then
    echo "      DETERMINISM: PASS (corpus & values reproduce identically)  [bar f]"
else
    echo "      DETERMINISM: FAIL" >&2
    diff solve_positions.txt solve_positions_rerun.txt >&2 || true
    diff pybind_values.txt pybind_values_rerun.txt >&2 || true
    exit 1
fi
rm -f solve_positions_rerun.txt pybind_values_rerun.txt

# ---------------------------------------------------------------------------
hr
echo "[3/4] fallback path  OTHELLO_FORCE_PYTHON=1  [bars c,d]"
# (c) fallback selected, import non-fatal, warning logged exactly once.
fb_err="$(mktemp)"
OTHELLO_FORCE_PYTHON=1 $PY - <<'PY' 2> "$fb_err"
import solver_backend as sb
assert sb.BACKEND == "python", "expected python backend, got " + str(sb.BACKEND)
# exercise the surface a little so a broken fallback would blow up here.
assert sb.Solver(22).solve_exact((1 << 36) - 1, 0) == 36
assert sb.legal_actions((1 << 14) | (1 << 21), (1 << 15) | (1 << 20)) == [9, 16, 19, 26]
print("      OK — BACKEND=python; import did not raise; surface usable  [bar c]")
PY
nwarn="$(grep -c -i 'pure-Python fallback' "$fb_err" || true)"
if [ "$nwarn" -eq 1 ]; then
    echo "      OK — fallback warning logged exactly once  [bar c]"
else
    echo "      FAIL — expected exactly 1 fallback warning, saw $nwarn" >&2
    cat "$fb_err" >&2; rm -f "$fb_err"; exit 1
fi
rm -f "$fb_err"

# (d) fallback values == oracle on the cheap subset (empties <= CHEAP_CAP).
echo "      building cheap subset (empties <= $CHEAP_CAP) and oracle slice"
CHEAP_CAP="$CHEAP_CAP" $PY - <<'PY'
import os
cap = int(os.environ["CHEAP_CAP"]); CELLS = 36
keep = []
with open("solve_positions.txt") as f, open("cheap_positions.txt", "w") as g:
    for line in f:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        pid, me, opp = s.split()
        if CELLS - bin(int(me) | int(opp)).count("1") <= cap:
            g.write(line if line.endswith("\n") else line + "\n")
            keep.append(pid)
ids = set(keep)
with open("py_values.txt") as f, open("py_values_cheap.txt", "w") as g:
    for line in f:
        t = line.split()
        if t and t[0] in ids:
            g.write(line)
print(f"      cheap subset: {len(keep)} positions")
PY
OTHELLO_FORCE_PYTHON=1 $PY pybind_values.py --in cheap_positions.txt > pyfb_values.txt 2>/dev/null
if diff py_values_cheap.txt pyfb_values.txt; then
    echo "      FALLBACK DIFFERENTIAL: PASS ($(wc -l < pyfb_values.txt) positions, empty diff)  [bar d]"
else
    echo "      FALLBACK DIFFERENTIAL: FAIL" >&2
    exit 1
fi

# ---------------------------------------------------------------------------
hr
echo "[4/4] regressions: frozen steps still green  [bar e]"
echo "      re-running ./run_solver.sh (step-2 differential + selftest + sweep)"
PYTHON="$PY" PER_EMPTY="$PER_EMPTY" ./run_solver.sh >/dev/null 2>&1 \
    && echo "      run_solver.sh: PASS" \
    || { echo "      run_solver.sh: FAIL — frozen step 2 regressed" >&2; exit 1; }
if [ "$RUN_MEASURE_FIRST" = "1" ]; then
    echo "      RUN_MEASURE_FIRST=1 -> re-running ./run_measure_first.sh (slow)"
    PYTHON="$PY" ./run_measure_first.sh >/dev/null 2>&1 \
        && echo "      run_measure_first.sh: PASS" \
        || { echo "      run_measure_first.sh: FAIL" >&2; exit 1; }
else
    echo "      (skipping run_measure_first.sh; set RUN_MEASURE_FIRST=1 to include it)"
fi

hr
echo "ALL STAGES GREEN — step 4 verified (bars a-f)."
