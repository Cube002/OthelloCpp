# 6×6 Othello — STEP 3 (measure-first): one-run implementation prompt

You are continuing a multi-step C++ engineering project. **This is STEP 3. Steps 1 and 2 are
complete, frozen, and verified.** Execute STEP 3 autonomously in a single session — plan, build,
validate incrementally, and deliver without waiting for confirmation. When STEP 3 is done, **stop**;
do not begin any later step.

---

## Files attached to this prompt

| File | Role |
|---|---|
| `othello_6x6_book_plan.md` | The full project spec. **Read §8 (measure-first) and §10 item 3 first — they define this step.** Also skim §2, §3, §3.1, §5–§7, §9. |
| `bitboard6.hpp` | **FROZEN** bitboard core (`namespace bb6`). Do not modify. |
| `solver.hpp` | **FROZEN** step-2 αβ WLD/EXACT solver + Zobrist TT + move ordering. Do not modify. |
| `solver_test.cpp` | Step-2 C++ driver: `--selftest`, `--diff`, `--sweep`. |
| `differential.py` | Step-2 Python harness: `gensolve`, `solveoracle`, `gensweep`, plus step-1 `gen`/`oracle`. |
| `environment.py`, `minimax_agent.py` | Dependencies of `differential.py` (array oracle + independent negamax). |
| `run_solver.sh` | Reproducible step-2 driver; all stages currently pass green. |

---

## 0. What this project is (no prior-session memory — this is your full context)

A near-perfect 6×6 Othello tournament agent built from **(a)** a precomputed **WLD opening book**
(stores the optimal move for every reachable my-turn position above an empty-count threshold
`E_exact`) plus **(b)** an **exact endgame solver** that solves any position with `≤ E_exact` empties
to terminal during play. No heuristic middle if the live solver reaches the book frontier in time.

Solved-game facts (oracle): 6×6 is strongly solved; perfect play → **second player wins 20–16**.
The 32-empty initial position is a loss for the mover. **Do not solve from the initial position** —
that is the multi-hour offline book build (steps 5–6), explicitly **out of scope here.**

The book stores WLD (sign-only) values (plan technique 6); exact disc-margin tiebreak is deferred to
v2. So the offline build cost is governed by **WLD** proof-tree sizes, not EXACT.

---

## 1. Environment

- **Container (your dev/validation box):** g++ 13.3 (`-std=c++17`), Python 3.12.3, numpy, **1 core,
  ~3.8 GB RAM.** Build with the exact flags in `run_solver.sh` (`-Wall -Wextra -Wpedantic -O2`).
- **Target hardware (where the offline solve actually runs — you have NO access to it):** the user's
  **24-core** laptop, RTX 5070, WSL2 conda env `OthelloCpp`. Your measurement harness must run there
  **unchanged** and **self-measure** per-core node rate and core count, then emit the projection and
  `E_exact` automatically. Do not hardcode numbers the laptop must produce.
- **Working-dir gotcha:** the `create_file` tool writes relative to `/home/claude`, while bash `~` is
  `/root`. Pick one working directory and use **absolute paths** throughout. Copy any read-only
  uploads into it before editing.

---

## 2. What is DONE and FROZEN (do not modify; verify only by regression)

**`bitboard6.hpp`** — frozen core, `namespace bb6`, bit = `row*6+col`, all mover-relative:
`gen_moves(me,opp)`, `apply_move_cell(me,opp,cell,&meO,&oppO)` (no side swap; child node =
`(oppO,meO)`), `is_terminal`, `count`, `legal_actions`, and portability shims `popcount64`/`ctz64`
(reuse these — **no raw `__builtin_*`**). Forced pass: moves==0 → if opp also has no move, terminal
margin `count(me)-count(opp)`; else `-search(opp,me,...)`.

**`solver.hpp`** — step-2 solver. Public API:
- `Solver(unsigned tt_bits = 22, uint64_t seed = 0x9E3779B97F4A7C15ULL)`, `clear_tt()`, public
  `uint64_t nodes` counter.
- `solve_exact(me,opp)` → optimal disc **margin** (full window; sign = WLD).
- `solve_wld(me,opp)` → **sign** value (narrow `[-1,+1]` window; prunes far harder).
- Solve-to-terminal, **no depth cap.** Zobrist TT stores full `(me,opp)` per slot (collision-proof),
  value + bound flag + best move, replace-by-depth (empties as depth proxy).
- **Correctness contract (already proven):** `value(TT on) == value(TT off)`; `sign(WLD) ==
  sign(EXACT)`; EXACT value ≡ the win-first objective (strictly monotone in margin). Differentially
  verified **byte-identical** vs an independent pure-Python negamax oracle over 184 corpus + 8 sweep
  positions up to **16 empties**; invariants green; compiles with **0 warnings**.

`solver_test.cpp`, `differential.py`, `run_solver.sh` are the step-2 harness; `run_solver.sh` runs
compile → `--selftest` → `gensolve` → `solveoracle` → `--diff` + `diff` → `gensweep` + `--sweep`, all
green.

**Why this matters for STEP 3:** the engine you are about to measure is already trusted up to 16
empties. STEP 3 pushes the *measurement* deeper and turns it into a projection + decision — it does
**not** re-litigate engine correctness beyond a regression check.

---

## 3. STEP 3 objective — measure-first (plan §8 + §10 item 3)

Produce the measured numbers that **fix `E_exact`** (the book frontier: book covers empties >
`E_exact`, live solver handles ≤ `E_exact`) and **confirm the offline full-solve is feasible**, plus a
**multicore go/no-go** recommendation. Five concrete sub-tasks:

**(A) Deep WLD sweep at 18, 20, 22, 24 empties.** WLD-to-terminal (this is what the book build
costs). For each depth, sample **≥ 25** realistic positions (reuse the `gensweep` playout-based
generator; extend its `--empties` targets). Record per position: empties, nodes, seconds, nodes/s.
Report **worst-case (max) and median** nodes & time per depth.

**(B) Per-ply node-growth fit + projection to the full solve.** Fit the geometric per-ply growth
factor from the 18/20/22/24 **WLD** points; project node count to **30 and 32** empties.
**Honest caveat (state it explicitly):** branching collapses toward the endgame, so the 18–24 slope
*understates* opening-side growth → the projection is **optimistic**; build in margin and say so. If
the laptop can afford it, recommend the user also sweep 26 to tighten the fit.

**(C) Full-solve time projection + multicore decision.**
`projected_time = projected_nodes / (measured_per_core_nps × cores)`. Compute for `cores = 1` and
`cores = 24` (parameterized). Apply plan §8.4: single-thread projection > ~6 h → **recommend**
technique 8 (multicore). **Recommend only — do not implement multicore (that is step 7).**

**(D) Direct `E_exact` measurement.** For a per-move budget `B` (default **15 s**, parameterized —
this is plan open-item §1.1 / risk R3), find the largest empty-count whose **worst-case** solve
finishes in `< B`. Use the **worst-case** over ≥ 25 realistic positions per depth (the agent must
clear *any* position it faces, not the average). Report:
- **`E_exact^WLD`** — the operative book frontier for v1 (runtime picks a winning/non-losing move via
  WLD-at-root; margin tiebreak is deferred).
- **`E_exact^EXACT`** — informational, for if the optional exact-margin tiebreak is adopted later.

Emit the full per-depth worst-case-time table so recomputing `E_exact` for a different confirmed `B`
is trivial.

**(E) Build TT sizing.** At 20 empties, sweep `tt_bits ∈ {22, 24, 25}` and measure nodes & nps
(correctness is already TT-size-invariant — this is purely **speed/memory**). Recommend a build TT
size with its memory cost (`2^tt_bits × sizeof(TTEntry)`), noting the container's 3.8 GB ceiling vs
the laptop's headroom.

---

## 4. Validation at depth — be honest about what is provable now

- The pure-Python oracle is **infeasible beyond ~16 empties** (plan §2: 20 empties failed in 15 s).
  You **cannot** differentially validate 18–24 against an independent full search — **do not attempt
  it**, and do not claim a validation you did not run.
- Trust chain you may rely on **and must exercise:**
  1. **Regression:** re-run `run_solver.sh` → still all green. Proves the frozen engine is unchanged.
     *Required.*
  2. **EXACT-vs-WLD sign agreement** on every position where EXACT still finishes within a sane
     per-position cap (≥ 18; 20 if feasible; attempt 22).
  3. **TT-consistency stress:** the same deep position must return an **identical value** across
     cleared-TT vs warm-TT vs different `tt_bits`, and when reached via a transposed parent. This
     catches deep TT bugs with no external oracle.
- Reproducing the **20–16** result / the **Feinstein** perfect-play line is **STEP 6, not step 3.**
  Do not run the full solve here.

---

## 5. Engineering constraints

- **Do not modify `bitboard6.hpp` or `solver.hpp`.** If a minimal *additive* hook is genuinely
  unavoidable (e.g. a root best-move getter that reads the root TT slot), justify it, keep it purely
  additive, and **re-run the full step-2 acceptance (`run_solver.sh`)** to prove zero regression
  before relying on it. Prefer putting all new logic in **new files** / additive `--flags`; do not
  rewrite the existing `--selftest`/`--diff`/`--sweep` behaviour.
- Reuse `bb6` primitives and the existing generator. No new raw builtins.
- **Project the full-solve time from WLD numbers** (book build = WLD), never from EXACT.
- **Long-run robustness** (22/24-empty solves can take minutes each). The harness MUST:
  - write **per-position results incrementally** (append / line-buffered) so an interrupted run still
    yields partial data;
  - support a **per-position wall-clock cap** that records `DNF` and moves on instead of hanging;
  - be **deterministic** (fixed seeds);
  - print a clear final report **and** write a machine-readable results file **and** a short markdown
    summary.
- **Container reality:** validate at depths that finish in a few minutes single-core (WLD 18/20/22 on
  a handful of positions; EXACT 18/20 for the sign check). The full ≥ 25-positions × {18,20,22,24}
  sweep is meant for the **laptop** — make it a **single command** the user runs there; it must
  self-measure per-core nps and core count and emit the projection + `E_exact` automatically.

---

## 6. Acceptance bars (match the rigor of steps 1–2)

1. Anything C++ you touch compiles clean under `-Wall -Wextra -Wpedantic -O2` (**0 warnings**).
2. `run_solver.sh` re-run is **still all green** (engine regression).
3. Deep WLD sweep yields per-position nodes/s and **worst + median** per depth {18,20,22,24}, with
   incremental logging **demonstrated** (e.g. show a partial results file from an interrupted/capped
   run).
4. EXACT-vs-WLD **sign agreement** holds on every position where EXACT finished.
5. **TT-consistency stress** passes: identical values across cleared/warm/different-`tt_bits` and via
   transposition, on a set of deep positions.
6. A reproducible driver (**`run_measure_first.sh`**, analogous to `run_solver.sh`) plus an analysis
   step that prints: WLD node-rate, per-ply growth factor, projected nodes @30 / @32, projected
   full-solve time @1 core and @24 cores, multicore go/no-go, `E_exact^WLD` and `E_exact^EXACT` for
   `B = 15 s` (with the full table), and a recommended build `tt_bits` + memory cost.

---

## 7. Deliverables

- The **measure-first harness**: a Python orchestrator (+ any minimal, additive C++ sweep extension in
  a new file or a new `--flag`; do **not** rewrite existing modes).
- **`run_measure_first.sh`** — reproducible, fixed seeds; runs the container-feasible validation and
  emits the report. The **same** script runs the full sweep on the laptop, parameterized by depths /
  positions-per-depth / cores / budget `B`.
- **`measure_first_summary.md`** — the tables, the projection (with method + optimism caveat), the
  `E_exact` decision, the multicore recommendation, and the build TT-size recommendation.
- `present_files` the deliverables, then a **concise** closing note: the container-measured numbers,
  the projection method, **exactly what the user must run on the 24-core laptop** to finalize
  `E_exact` and the build go/no-go, and an explicit statement that **steps 4–7 were not started.**

---

## 8. STOP

Do **STEP 3 only.** Do **not** build pybind11 bindings (step 4), the opening book (step 5), the
20–16 / Feinstein full-solve validation (step 6), or multicore / endgame-leaf specialization (step
7). Deliver, then stop.
