# Step 4 — pybind11 bindings + Python fallback solver + import-fallback

**Hand this to a fresh implementation session pointed at `~/projects/OthelloCpp`
(conda env `OthelloCpp`, WSL2).** It is self-contained; the only background it
assumes is the attached plan (`othello_6x6_book_plan.md`) and the existing
files listed at the bottom.

---

## 0. Where we are (carry-forward facts — do not re-derive)

Steps 1–3 of the plan are **done and frozen**:

- **Step 1** — `bitboard6.hpp`: 6×6 bitboard core (move-gen / flips / pass /
  terminal / count), differential-tested against the array oracle across ~58k
  positions. **Frozen.**
- **Step 2** — `solver.hpp`: negamax αβ EXACT + WLD solver with a Zobrist TT and
  move ordering, mover-relative `(me, opp)` masks, solve-to-terminal (no depth
  cap). Validated: `value(TT on) == value(TT off)`, `sign(WLD) == sign(EXACT)`,
  and EXACT margins byte-identical to an independent Python search oracle.
  **Frozen.**
- **Step 3** — measure-first. On the target laptop, **single-thread**:
  - **`E_exact = 20`** at the assumed 15 s per-move limit (2 s safety → 13 s
    effective budget): worst-case 20-empty solves clear in ≤ 13 s, 22 do not.
  - per-ply node growth ≈ **×2.40** (fit R² = 0.997); full opening solve
    (32 empties) ≈ 8.9×10¹¹ nodes ≈ **3.2 days single-thread / ~3.2 h on 24
    cores** under ideal scaling. (Multicore + symmetry are deferred techniques;
    not needed for step 4.)

The per-move time limit is still **unconfirmed** (plan §1 open-item 1 / R3);
15 s is the working assumption. `E_exact = 20` is the working book frontier.

**What is NOT built yet:** any Python-callable entry point. `solver.hpp` is pure
C++; nothing imports it. That is exactly what this step adds.

---

## 1. Goal of this step (plan §3, §3.1, §10 step 4, R2)

Expose the **frozen** solver to Python and make it impossible for a missing /
wrong-platform compiled extension to break the agent:

1. **pybind11 bindings** over `solver.hpp` (and the `bb6` primitives), built as
   an importable extension module.
2. A **pure-Python fallback solver** with a byte-identical Python API, so the
   agent still runs (slower, never illegally) if the extension can't load.
3. A **try-import-with-fallback loader**: one public Python module that yields
   the C++ backend when present and silently degrades to Python otherwise.
4. **Validation across the Python boundary**: the bound C++ `solve_exact` must
   return the same margins as the independent oracle on the step-2 corpus, and
   the fallback path must be exercised and proven value-identical on the cheap
   subset.

This step does **not** build the opening book or the full `StudentAgent` (that
is step 5, which consumes this module). Keep scope to bindings + fallback +
their verification.

---

## 2. Frozen contract — do not modify

- **Do not touch** `bitboard6.hpp` or `solver.hpp`. The bindings `#include` them
  and call into `bb6::` / `solver::Solver` only. If you find yourself wanting to
  edit a header, stop — wrap it from the binding side instead.
- **Do not touch** `environment.py` or `minimax_agent.py`. The fallback **reuses**
  `minimax_agent`'s already-validated exact search (see §4); it does not
  reimplement or edit it.
- `solver_test.cpp` and `differential.py` may be **extended** (additive only) if
  genuinely needed, but the existing regressions must stay green:
  `run_solver.sh` (step 2) and `run_measure_first.sh` (step 3) must both still
  pass unchanged. Prefer adding *new* small files over editing these.
- Determinism is part of the contract: fixed Zobrist seed (already in
  `solver.hpp`), fixed corpus seeds, reproducible builds.

---

## 3. Deliverables (new files)

1. **`bindings.cpp`** — the pybind11 module. Suggested module name
   `othello_cpp`. Expose, all in the **mover's frame**, cell index `= row*6+col`,
   pass `= 36` (must match `environment.py` / `bitboard6.hpp` exactly):
   - A `Solver` class mirroring `solver::Solver`:
     `Solver(tt_bits=22)`, `.solve_exact(me, opp) -> int` (signed disc margin),
     `.solve_wld(me, opp) -> int` (sign-correct value), `.clear_tt()`,
     `.set_use_tt(bool)`, `.set_ordering(bool)`, and a readable `.nodes`.
     Exposing the class (not just free functions) lets the runtime reuse one TT
     across moves.
   - Convenience free functions over `bb6`: `gen_moves(me, opp) -> int`,
     `legal_actions(me, opp) -> list[int]`, `apply_move(me, opp, cell)
     -> (me2, opp2)`, `is_terminal(me, opp) -> bool`, `count(x) -> int`.
   - A module attribute `__backend__ = "cpp"`.
   - Marshal masks as unsigned 64-bit; only the low 36 bits are ever set.

2. **`setup.py`** (pybind11 build) — one build description that works under
   **both** toolchains (plan §3.1): `g++` in WSL → `othello_cpp*.so`; MSVC on
   native Windows → `othello_cpp*.pyd`. Use `pybind11.setup_helpers`
   (`Pybind11Extension`, `build_ext`), C++17, `-O2` (and `/O2` is fine via the
   helper defaults). Keep it to the standard
   `pip install -e .` / `python setup.py build_ext --inplace` flow.

3. **`solver_backend.py`** — the single public import surface. Behaviour:
   - Try `import othello_cpp`; on success re-export its `Solver` + free
     functions and set `BACKEND = "cpp"`.
   - On `ImportError` (or if env var `OTHELLO_FORCE_PYTHON=1` is set — this is
     the test hook for the fallback path), fall back to the pure-Python solver
     (§4) and set `BACKEND = "python"`.
   - The fallback must be **silent and logged, not fatal**: `logging.warning(...)`
     once, never raise, never print spam (plan §3.1 pt 3 / R2). Importing
     `solver_backend` must always succeed.

4. **`pybind_values.py`** — value emitter mirroring `solver_test --diff` but
   through the binding. Reads `id me opp` lines, prints `"<id> VALUE <margin>"`
   using `solver_backend`'s `Solver.solve_exact` (TT on, fresh `Solver`). This
   stays runnable regardless of backend; with the C++ backend it validates the
   binding, with the forced-Python backend it validates the fallback.

5. **`run_bindings.sh`** — the step-4 driver, **styled exactly like
   `run_solver.sh`** (`set -euo pipefail`, numbered `[k/n]` stages, `hr`
   separators, fixed seeds, env-overridable knobs). Stages in §5.

> Optional but encouraged: a short `README` note (or comment block in
> `run_bindings.sh`) recording the **exact MSVC command** to build the `.pyd`
> natively on Windows, so the build-both strategy (§3.1) is documented even
> though a WSL session can only produce and verify the `.so`.

---

## 4. The pure-Python fallback (reuse, don't rewrite)

`minimax_agent.py` already contains the validated exact search used as the
step-2 oracle. The fallback `Solver` must wrap it, not reimplement it, so
value-parity with the oracle holds **by construction**:

- `solve_exact(me, opp)`: instantiate `MinimaxAgent(board_size=6, use_tt=False,
  ordering=True)`, set `depth = 2*empties + 8`, reset `nodes/cutoffs/deadline/tt`,
  call `_negamax(me, opp, depth, -inf, +inf)`, then convert the win-base score to
  a signed margin exactly as `differential.py:cmd_solveoracle` does
  (`v>0 → v-WIN_BASE`, `v<0 → v+WIN_BASE`, else `0`). Copy that conversion
  verbatim.
- `solve_wld(me, opp)`: return `solve_exact(...)` (its **sign** is the WLD
  answer; magnitude is irrelevant to callers of WLD). No narrow-window needed —
  the fallback optimizes for correctness, not speed.
- Free functions (`gen_moves`, `apply_move`, `legal_actions`, `is_terminal`,
  `count`) reuse `MinimaxAgent`'s bit helpers / `environment` semantics so the
  Python and C++ surfaces are interchangeable.

Speed reality (state it in a comment, don't try to fix it): pure-Python exact
solving caps at ~14–16 empties in 15 s (plan §2). On the fallback path the live
solver therefore *cannot* clear the `E_exact = 20` frontier in time — that is
expected and is precisely why the runtime agent (step 5, §7) keeps a heuristic
safety move. The fallback's job here is correctness-parity + never-crash.

---

## 5. `run_bindings.sh` stages + acceptance bars

```
[0/4] build         pip install -e .   (or build_ext --inplace) — must be clean
[1/4] smoke         import othello_cpp; assert __backend__=="cpp";
                    sanity values by hand: solve_exact(FULL,0)==+36,
                    solve_exact(0,FULL)==-36, and the initial position is a
                    second-player win (plan §0: perfect play → 16–20 / +4 for P2).
[2/4] cpp values    reuse step-2 corpus:
                      differential.py gensolve  --out solve_positions.txt ...
                      differential.py solveoracle --in solve_positions.txt > py_values.txt
                      pybind_values.py --in solve_positions.txt > pybind_values.txt
                      diff py_values.txt pybind_values.txt   (empty == PASS)
[3/4] fallback      OTHELLO_FORCE_PYTHON=1:
                      assert solver_backend.BACKEND=="python" and import didn't raise;
                      on the CHEAP subset (empties<=12) run pybind_values.py and
                      diff against py_values.txt for those ids (empty == PASS).
```

**Acceptance bars (all must hold; script exits non-zero on any failure):**
- **(a) builds clean** under the project's warning flags, produces an importable
  `othello_cpp` extension.
- **(b) C++-via-Python == oracle**: `diff py_values.txt pybind_values.txt` is
  empty over the full step-2 corpus (proves the binding marshals `uint64`
  masks and returns margins with no corruption across the FFI boundary).
- **(c) fallback selected & non-fatal**: with `OTHELLO_FORCE_PYTHON=1`,
  `BACKEND=="python"`, import never raises, the warning is logged once.
- **(d) fallback == oracle** on the cheap subset (empties ≤ 12): value-identical.
- **(e) regressions green**: `./run_solver.sh` and `./run_measure_first.sh`
  still pass (run them, or at least confirm `solver_test` is unchanged).
- **(f) deterministic**: re-running reproduces identical corpora and values.

---

## 6. Notes / pitfalls

- The binding is the FFI boundary — the most likely bug class is mask
  marshaling (sign/width) and the `(me, opp)` frame convention, which is why bar
  (b) diffs through Python rather than trusting the already-passing
  `solver_test --diff`.
- Keep `differential.py` free of any *import-time* dependency on the compiled
  extension (it must run as the oracle on a machine with no `.so`). That's why
  the binding values live in a separate `pybind_values.py`.
- Don't expand the public API beyond what step 5 (book builder + `StudentAgent`)
  will need: a reusable `Solver` (persistent TT across moves) + `solve_exact` /
  `solve_wld` + the few primitives above. Resist adding speculative surface.

## 7. Open items (unchanged from the plan — confirm with the professor)

1. Per-move **time limit** (sets `E_exact`; currently assumed 15 s → 20 empties).
2. Whether a **search/book** agent satisfies the RL/"trained" grading minimum.
3. Tournament machine **OS/arch** (this is the reason for build-both + fallback).
