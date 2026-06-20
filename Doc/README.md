# 6×6 Othello — Exact Solver & Opening-Book Agent

This repository builds a near-perfect tournament agent for **6×6 Othello**. The
design goal is to remove the heuristic "middle game" entirely: a precomputed
**opening book** stores the game-theoretically optimal move for every reachable
position above an empty-count threshold, and a compiled **exact endgame solver**
solves any position at or below that threshold to the terminal during play.
Where the book meets the solver, play is perfect.

This document describes **what currently exists and how it fits together**, so
the code is easy to read, run, and extend. The forward-looking specification
(rationale, optimization rankings, risk register, full roadmap) lives separately
in `othello_6x6_book_plan.md`; this README is the implementation's-eye view.

---

## Status at a glance

The build proceeds in the ordered steps defined in the plan (§10). Steps 1–7 are
complete and verified; step 8 is pending.

| Step | What | State | Where |
|---|---|---|---|---|---|
| 1 | Bitboard core (move-gen, flips, pass, terminal, count) | **done, frozen** | `bitboard6.hpp` |
| 2 | αβ EXACT/WLD solver + Zobrist TT + move ordering | **done** | `solver.hpp` |
| 3 | Measure-first sweep; fix `E_exact`; project full solve | **done** | `run_measure_first.sh` |
| 4 | pybind11 bindings + Python fallback + import-fallback | **done, frozen** | `bindings.cpp`, `solver_backend.py`, `setup.py` |
| 5a | D4 symmetry canonicalization + base-3 packing | **done, frozen** | `symmetry.hpp`, `symmetry.py` |
| 5b | Offline book builder + runtime `StudentAgent` | **done** | `book_builder.py`, `student_agent.py`, `run_build_book.sh` |
| 6 | Symmetry-aware TT (canonicalize before hashing) | **done** | `solver.hpp`, `solver_tt_test.cpp`, `run_symmetry_tt.sh` |
| 7 | Validation (reproduce 20–16; Feinstein line) | **done** | `gen_feinstein_corpus.py`, `run_feinstein_check.sh` |
| 8 | Multicore + endgame specialization (only if needed) | pending | — |

"Frozen" means the file is a stable dependency: later code builds *on top of* it
and never edits it. See [Maintenance](#maintenance--how-to-extend-safely).

Key measured results (baseline run, single-threaded, 24-core target
hardware):

| Metric | Value |
|---|---|
| C++ solver throughput | ~2.55M nodes/s (median at 20–22 empties) |
| `E_exact` (max empties solved in ≤13 s) | **20** (worst-case 12.53 s) |
| 22 empties worst-case | 123M nodes, 47.5 s — exceeds budget |
| Per-ply node growth | ×**2.40** per empty (R² = 0.997) |
| Full root solve (32 empties) | 8.86×10¹¹ nodes → **~4 h on 24 cores** |
| Step-2 regression | 184 positions, 0-value diff vs independent oracle |
| Step-4 binding | 99 positions, 0-value diff via pybind11 |
| Step-4 fallback | 98 positions, 0-value diff (pure Python, ≤12 empties) |
| Step-1 bitboard diff | 58,776 positions, 480,553 checks — all PASS |
| Step-5a symmetry correctness | 5 checks: perm bijection, value invariance, canonical form, base-3 RT, determinism — all PASS |
| Step-5a `canonicalize + pack_key` throughput | **1.18M ops/s** (844 ns/op) — book builder hot path |
| Step-5a `pack_key` throughput | 13.4M ops/s (74 ns/op) |
| Step-5a `permute_mask` throughput | 125M ops/s (8 ns/op) |
| Step-6 sym-tt self-test: 7 symmetric variants | 100% TT hit (1 node each vs 2.16M original) — all value signs match |
| Step-6 sym-tt bench (50 pos × 8 variants) | **91.1% node reduction, 2.35× speedup** vs sym_tt off |
| Step-6 sym-tt diff (109 positions) | 0-value diff vs independent Python oracle |
| Step-7 Feinstein corpus replay | 33 plies, final Black 16 – White 20 — PASS |
| Step-7 transform determined from fixed initial grids | t=1 (90° CW) — verified cell-by-cell vs env_init; 2×2 centre [B,W;W,B] symmetric under {id,R180,D1,D2} → t=1,3,4,5 all work, t=1 hardcoded for determinism |
| Step-7 exact diff (shallow, ≤20 empties) | 21 positions, 0-value diff, all invariants PASS |
| Step-7 WLD sign check (deep, 21–22 empties) | 2 positions: 22e Black → LOSS, 21e White → WIN — PASS |

---

## The core idea: one solver, two uses

There is a single search engine. It is used in two places:

The **offline book builder** (step 5) will run it to solve the shallow opening
region exhaustively and dump the optimal move for each "my-turn" position into a
compact on-disk table. The **online agent** (step 5's `StudentAgent`) will run
the *same* engine at the table during play: look the position up in the book,
and if it has fallen past the frontier (≤ `E_exact` empties), solve it live to
the terminal.

Everything is keyed on **empty-square count**, never on ply number. Passes
decouple ply from emptiness, so empties is the only stable measure of "how deep
into the game" a position is. The book covers positions with `empties > E_exact`;
the live solver handles `empties ≤ E_exact`.

---

## Conventions you must know before reading any file

These are shared by the C++ and Python sides and are the single biggest source
of confusion if missed. Internalize them first.

**Mover's frame.** A position is the pair of bitmasks `(me, opp)`, always from
the perspective of the side to move: `me` = the discs of whoever is about to
play, `opp` = the other side. Because the competition hands the agent a board
that is *already relative to the side to move*, side-to-move is implicit and a
single book serves both colours. There is no "black/white" anywhere in the
search code — only "me/opp".

**Bit layout.** Cell `(row, col)` is bit index `row*6 + col`. The board has 36
cells, so only the low 36 bits of each `uint64` are ever set; bits 36–63 are
always zero. The full-board mask is `(1 << 36) - 1`.

**Action encoding.** An action is an integer `0..35` meaning that cell, with
`row = a // 6`, `col = a % 6`. Action `36` is **pass**, legal only when no
placing move exists. This matches `OthelloEnv` exactly.

**Apply does not swap sides.** `apply_move` returns the new `(me, opp)` still in
the *mover's* frame — it places the disc and flips, but does not hand the turn
over. Swapping to the opponent's turn is just `(opp', me')` and is the caller's
job. Keeping apply side-stable is what makes the differential test unambiguous.
In the search, the recursive child is therefore `negamax(opp', me', ...)` with a
negated window.

**Margin sign is the result.** The solver returns a signed disc margin
`count(me) - count(opp)` under optimal play. Its **sign** is the win/loss/draw
outcome from the mover's perspective; positive = the side to move wins.

---

## File reference

The repository is small and deliberately layered. Each file has one job.

### `bitboard6.hpp` — the frozen core (186 lines)

The board representation and the four primitives everything else is built on:
move generation, flip application, pass/terminal detection, and disc count. No
search, no table, no Python — just the rules, expressed in bit operations.

The 6×6 shift masks are generated from the geometry at compile time
(`constexpr`), not hand-typed as hex constants, so there is nothing to mistype.
Each of the 8 ray directions carries a precomputed source mask — "cells whose
neighbour in this direction is still on the board" — and the mask is applied
*before* shifting, which is what kills wraparound across the board edges. The
popcount and bit-scan operations are wrapped behind a small platform shim
(`_MSC_VER` vs GCC/Clang vs a portable fallback) so the same source compiles
under both MSVC and g++ later without retrofitting.

Public surface (namespace `bb6`): `gen_moves`, `apply_move` / `apply_move_cell`,
`has_move`, `is_terminal`, `count`, `legal_actions`, plus the constants `N`,
`CELLS`, `FULL`, `PASS` and the `popcount64` / `ctz64` shims.

### `solver.hpp` — the solver with symmetry-aware TT (245 lines)

Negamax + alpha-beta over `(me, opp)` masks, mover-relative, **solving all the
way to terminal** (no depth cap — the search only bottoms out at double-pass
terminals, so every returned value is a true game-theoretic value). It builds on
`bitboard6.hpp` and `symmetry.hpp`, and never reimplements any rule logic.

Two entry points on the `Solver` class:

`solve_exact` uses the full window `[-INF, +INF]` and returns the exact optimal
disc margin. `solve_wld` uses a narrow `[-1, +1]` window that proves only the
*sign* of the value (win / draw / loss) and prunes much harder; it is
sign-equivalent to the exact result and is what the book build will use.

The **Zobrist transposition table** uses a `std::mt19937_64` with a fixed seed
(deterministic). Each slot stores the full `(me, opp)` alongside the value, so a
hash collision can never return a wrong answer — a mismatched slot is simply a
miss. Slots carry a value, a bound flag (exact / lower / upper for fail-soft αβ),
and the best move; replacement keeps the more expensive (more-empties) subtree.
A correctness contract is honoured deliberately: TT bounds trigger an immediate
cutoff against the *original* window only (the window is never
narrowed-then-continued), which guarantees `value(TT on) == value(TT off)` for
any window — a property the test harness checks empirically.

**Symmetry-aware hashing** (step 6): at every `negamax` entry, the position is
canonicalized via `sym::canonicalize(me, opp)` before any TT operation. All 8 D4
symmetric variants of a position therefore map to the same canonical slot,
converting the ~844 ns/node canonicalization cost into a massive TT-sharing win.
The stored best‑move is transformed to the canonical frame via `sym::PERM` on
write and back via `sym::inverse_transform` on read. A `set_sym_tt(false)` toggle
restores the original non-canonical hashing for benchmarking.

**Move ordering** is TT-best-move first, then corner priority, then
fastest-first (minimize the opponent's mobility). It can be toggled off for
differential testing.

### `solver_test.cpp` — the C++ test/measurement driver (287 lines)

A command-line harness with three modes:

`--selftest` runs hardcoded tiny endgames (0–1 empties) whose values are obvious
by hand, plus the cross-mode invariants on them.

`--diff positions.txt` emits `"<id> VALUE <margin>"` for each position using the
EXACT solver, in a format byte-identical to the Python oracle — so the two can be
`diff`ed. It also asserts, per position, the cheap invariants
`value(TT on) == value(TT off)` and `sign(WLD) == sign(EXACT)`, and exits
non-zero on any violation.

`--sweep positions.txt [repeats]` is the measure-first mode: for each position it
clears the TT, solves EXACT and WLD, and prints nodes / time / nodes-per-second.
The optional `repeats` argument (default 1) solves each position several times
from a *cold* table and reports the minimum wall time, which strips scheduler
noise from the few deep positions that drive the timing decision. With
`repeats = 1` the output is identical to the original step-2 behaviour, so the
step-2 driver is unaffected.

### `environment.py` — the reference rules engine (327 lines)

The competition-style `OthelloEnv`: an array-based (not bitboard) Othello
implementation with `step`, `reset`, legal-move generation, flipping, and
win/terminal detection. It is the **independent oracle** for differential
testing — it shares no representation with the bitboard code, so a wrong shift or
edge guard in C++ cannot be masked by a matching bug here. It also defines the
exact observation/action format the eventual agent must consume.

Note its constructor defaults to `board_size=5`; this project always
instantiates it with `board_size=6`.

### `minimax_agent.py` — the pure-Python bitboard solver (300 lines)

A self-contained negamax + alpha-beta agent using the same bit-packing scheme as
the C++ core, with iterative deepening, optional transposition table, move
ordering, and an anytime time budget. Two roles: it is the original performance
baseline, and — run with a full window, TT off, and depth set past the terminal
— it is the **value oracle** for the solver (this is exactly how
`differential.py solveoracle` uses it). Step 4's Python fallback solver will wrap
this same search so the agent still runs if the compiled extension fails to load.

### `differential.py` — the Python harness (570 lines)

The glue that turns the oracle into tests and measurements. Subcommands:

`gen` / `oracle` are the **step-1** differential: generate a corpus of positions
(random self-play + arbitrary dense boards + crafted edge cases) and emit the
oracle's answers for move-gen, terminal, count, and apply — to diff against
`solver_test`'s primitive outputs.

`gensolve` / `solveoracle` are the **step-2** differential: generate a corpus
banded by empty count (plus near-terminal and forced-pass cases) and emit the
oracle's exact margins, to diff against `solver_test --diff`.

`gensweep` generates the **step-3** measurement positions (a few per target empty
count). `project` is the step-3 analysis: it reads a `--sweep` table and prints
the worst-case-solve-time table per empty count, computes `E_exact` for a given
per-move limit and safety margin, fits the node-growth curve, and projects the
full-solve cost. It deliberately has no import-time dependency on any compiled
extension, so it always runs as a pure oracle.

### `run_solver.sh` (76 lines), `run_measure_first.sh` (103 lines), `run_bindings.sh` (239 lines), and `run_symmetry_tt.sh` (59 lines)

The reproducible drivers. Both use `set -euo pipefail`, numbered stages, fixed
seeds, and env-overridable knobs, so any failing stage aborts with a non-zero
exit code and a re-run reproduces identical corpora.

`run_solver.sh` is the **step-2 regression**: compile clean → self-tests → build
the differential corpus → independent oracle margins → C++ EXACT margins +
in-process invariants → `diff` (empty == pass) → a measurement sweep.

`run_measure_first.sh` is the **step-3** driver: compile clean → correctness gate
(self-tests + a shallow sign-check of the C++ solver against the oracle) →
measurement sweep with cold-TT repeats → the `project` analysis that prints
`E_exact` and the full-solve projection.

### `solver_backend.py` — the try-import loader (208 lines, step 4)

The single public import surface for the solver (plan §3.1, §10 step 4).
Downstream code (the future book builder and `StudentAgent`) imports from here
and never touches `othello_cpp` directly. On import it tries the compiled C++
extension first; if that fails (or if `OTHELLO_FORCE_PYTHON=1` is set), it falls
back to a pure-Python solver wrapping `minimax_agent`'s validated exact search.
The fallback is **silent, logged once, and never fatal** — importing this module
always succeeds. Public surface is byte-identical across both backends: `Solver`,
`gen_moves`, `legal_actions`, `apply_move`, `is_terminal`, `count`, and `BACKEND`
("cpp" | "python").

### `symmetry.hpp` — the D4 symmetry + base-3 encoding core (step 5a)

Header-only C++ implementation of 8 × 36 D4 permutation tables (constexpr,
computed at compile time), `canonicalize`, `apply_symmetry`,
`inverse_transform`, and collision-free `pack_key` / `unpack_key` over base-3
uint64 keys. Built on `bitboard6.hpp` for bit iteration (`bb6::ctz64`). All
tables are bijections verifiable at compile time. The public API is in
namespace `sym` and is inline — designed for the hot path.

Run the microbenchmark to measure throughput:
```bash
g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 -march=native \
    symmetry_bench.cpp -o symmetry_bench
./symmetry_bench
```
Results on the target hardware: `canonicalize + pack_key` (the book builder
hot path) runs at **1.18M ops/s** (844 ns/op), which is negligible compared
to solver time (~0.39 µs per solver node at 2.55M nodes/s).

### `symmetry_test.cpp` — the C++ self-verification driver (step 5a)

Compiled and run like the solver test:
```bash
g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 symmetry_test.cpp -o symmetry_test
./symmetry_test
```
Checks the 5 bars: permutation bijection + inverse round-trip, solver value
invariance under all 8 transforms (`solver::Solver`), canonical-form
consistency, base-3 round-trip on 100 random positions, and determinism.
Exits 0 with `ALL SYMMETRY CHECKS PASSED`; exits 1 on failure.

### `symmetry_bench.cpp` — microbenchmark for symmetry throughput (step 5a)

Compiles to a standalone executable that runs a correctness gate then measures
operations/second for the hot-path functions: `canonicalize + pack_key`,
`pack_key`, `unpack_key`, `permute_mask`, `apply_symmetry`. Uses cold-TT
timing with repeats (same methodology as `run_measure_first.sh`).

```bash
g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 -march=native \
    symmetry_bench.cpp -o symmetry_bench
./symmetry_bench
```

### `symmetry.py` — Python reference / fallback (step 5a)

Pure-Python implementation of the same D4 symmetry + base-3 encoding. Used as
the fallback surface in `solver_backend.py` when the compiled C++ extension is
unavailable or stale. Self-verification via `python3 symmetry.py` checks the
same 5 bars. `solver_backend.py` imports and re-exports its functions when the
C++ symmetry bindings are not present.

### `book_builder.py` — offline opening-book builder (331 lines, step 5b)

Two-pass DFS with transposition table, negamax, and ``solve_wld`` at
the ``E_exact = 20`` frontier.  Each pass traverses every reachable position
from the initial board; the first pass stores entries for Player 1's turns,
the second for Player 2's turns.  Positions are canonicalised via D4
symmetry and packed into uint64 keys.  Output is a sorted, deduplicated
``.npz`` file with ``keys`` (uint64) and ``moves`` (uint8) arrays.

The transposition table ``_tt`` maps ``(me, opp, agent_turn) → (value, action)``,
preventing the exponential path explosion that would otherwise occur when
the same position is reached through different move sequences.

Progress is printed every 10 seconds during DFS traversal and every 2 000
``solve_wld`` calls during the solve phase.

```bash
.venv/bin/python book_builder.py opening_book.npz   # takes ~1-3 days
```

### `student_agent.py` — tournament agent with book + live solve + heuristic (130 lines, step 5b)

Conforms to the competition ``StudentAgent`` interface.  Three-tier action
selection:

1. **Book lookup** — ``np.searchsorted`` on the sorted key array (O(log n)).
2. **Live solve** — for positions with ≤ 20 empties, tries every legal move
   and picks the best via ``-solve_wld(child)``.
3. **Heuristic fallback** — corner/edge/flip-count score.

The agent uses ``inverse_transform(stored_move, sym_t)`` to map the
canonical-frame stored move back to the current board's symmetry frame.

### `run_build_book.sh` — reproducible driver for step 5b (181 lines)

Five stages, styled after ``run_solver.sh``:

| Stage | What |
|---|---|
| 0 | Compile check (``solver_tt_test`` still builds clean) |
| 1 | Build the opening book (calls ``book_builder.py``) |
| 2 | Verify the initial position has a book entry (20-16 second-player win) |
| 3 | Spot-check 100 random entries against the live solver |
| 4 | Self-play: ``StudentAgent`` vs random, 10 games, agent never loses |
| 5 | Baseline regressions (``run_solver.sh`` still passes) |

### `bindings.cpp` — the pybind11 FFI layer (175 lines, steps 4 & 5a)

The C++-to-Python boundary. It `#include`s the frozen `bitboard6.hpp` and
`solver.hpp`, wraps `solver::Solver` and the `bb6::` primitives in pybind11
module bindings, and exposes them as `othello_cpp`. Every mask crosses the
boundary as an explicit `uint64_t` (no sign/width ambiguity). This file is also
frozen: it only calls into the headers and never reimplements board logic.

### `setup.py` — build configuration for the compiled extension (60 lines, step 4)

A single `setuptools` + `pybind11.setup_helpers` build description that works
under both toolchains: **g++ on WSL/Linux** (produces `othello_cpp*.so`) and
**MSVC on Windows** (produces `othello_cpp*.pyd`). The `build_ext --inplace`
command drops the compiled module next to the source files.

### `pybind_values.py` — value emitter through the Python surface (54 lines, step 4)

A thin script that reads a corpus of `id me opp` lines and emits
`<id> VALUE <margin>` through `solver_backend`, mirroring `solver_test --diff`.
It is backend-agnostic — with the C++ backend it validates the pybind11 binding
end-to-end; with `OTHELLO_FORCE_PYTHON=1` it validates the pure-Python fallback.
The output is byte-identical to `differential.py solveoracle`, so the two can be
`diff`-ed directly.

### `solver_tt_test.cpp` — the symmetry-aware TT verification driver (step 6)

A standalone test with three modes:

`--sym-tt-self-test` generates one random midgame position (12–20 empties),
solves it to fill the TT, then solves all 7 symmetric variants *without clearing
the TT*. It asserts that every variant returns the same value sign and uses ≤5%
of the original node count — proving the TT hit fires for symmetric siblings.

`--sym-tt-bench N` generates N random positions, creates all 8 D4 variants of
each (8×N solves total), and times the batch with `sym_tt` enabled vs disabled.
Reports node reduction percentage and speedup ratio.

`--sym-tt-diff positions.txt` reads an `id me opp` corpus, solves each position
with symmetry-aware TT, and emits byte-identical output to the Python oracle
(format: `id VALUE margin`) for `diff`-based verification. Each output line is
followed by a `#` comment showing the node count.

### `run_symmetry_tt.sh` — the step-6 reproducible driver (step 6)

Styled after `run_solver.sh`: `set -euo pipefail`, numbered stages, fixed seeds.
Compiles clean → self-test → shallow-corpus diff against the oracle → bench 200
positions × 8 variants. Any failure exits non-zero.

### `run_bindings.sh` (239 lines, step 4)

The reproducible step-4 driver. Styled after `run_solver.sh`: `set -euo pipefail`,
numbered stages, fixed seeds. Its bars are:

| Bar | What | Checked by |
|---|---|---|
| (a) | Build clean + smoke margins through the binding | stages [0/4]–[1/4] |
| (b) | Binding values == independent oracle | stage [2/4] diff |
| (c) | Fallback imports, warns once, surface usable | stage [3/4] |
| (d) | Fallback values == oracle on cheap subset (≤12 empties) | stage [3/4] diff |
| (e) | Frozen step-2 regression still green | stage [4/4] `run_solver.sh` re-run |
| (f) | Determinism (corpus & values reproduce identically) | stage [2/4] re-run check |

---

## Build & run

Everything is header-only C++ plus standard Python (`numpy` is the only
third-party dependency, used by the oracle and the analysis). The project uses
**uv** for package management with a `.venv` virtual environment under WSL2.

Compile and self-test the solver directly:

```bash
g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 solver_test.cpp -o solver_test
./solver_test --selftest
```

Run the full step-2 regression (proves the solver matches the independent oracle
over the whole corpus):

```bash
./run_solver.sh
```

Run the step-4 bindings + fallback verification (compiles the `.so`, validates
margins through pybind11 against the independent oracle, exercises the
pure-Python fallback, and re-runs the step-2 regression):

```bash
./run_bindings.sh
```

Run the measure-first analysis (prints the worst-case-time table, `E_exact`, and
the full-solve projection). Knobs are env-overridable:

```bash
./run_measure_first.sh
# e.g. a deeper band and a different assumed limit:
SWEEP_EMPTIES="14,16,18,20,22,24" TIME_LIMIT=5 CORES=24 ./run_measure_first.sh
```

To re-derive `E_exact` for a *different* confirmed time limit without re-running
the (slow) sweep, re-read the already-produced table:

```bash
python3 differential.py project --in sweep_measure.txt --limit <seconds>
```

Run the step-6 symmetry-aware TT verification (self-test, value diff, and bench):

```bash
./run_symmetry_tt.sh
```

---

## Verification strategy

The project's correctness rests on **differential testing against an independent
oracle**. The bitboard/solver code under test and the array-based `OthelloEnv`
oracle share no representation, so they cannot share a bug — agreement across a
large, varied corpus is strong evidence of correctness. The corpus deliberately
mixes realistic self-play positions (which exercise passes and terminals) with
arbitrary dense boards (which stress every direction's edge guard in
configurations that never arise in real games).

On top of the cross-implementation diff, the C++ side asserts two cheap internal
invariants on every position it touches: turning the transposition table on must
not change any value, and the narrow WLD window must agree in sign with the full
EXACT search. Together these form the acceptance bars the drivers enforce:

| Bar | Property | Checked by |
|---|---|---|---|---|
| (a) | EXACT margins match the independent oracle | `run_solver.sh` diff |
| (b) | `value(TT on) == value(TT off)` and `sign(WLD) == sign(EXACT)` | `solver_test --diff` per position |
| (c) | Hardcoded tiny endgames return hand-verified values | `solver_test --selftest` |
| (d) | Binding margins (via pybind11) match the independent oracle | `run_bindings.sh` bar (b) |
| (e) | Pure-Python fallback margins match the oracle (≤12 empties) | `run_bindings.sh` bar (d) |
| (f) | Fallback import never crashes, logs warning exactly once | `run_bindings.sh` bar (c) |
| (g) | Determinism: corpus & values reproduce byte-identically | `run_bindings.sh` bar (f) |
| (h) | Symmetry-aware TT preserves value correctness | `run_symmetry_tt.sh` — 109 positions, 0-value diff vs oracle |
| (i) | Symmetric variants hit the TT (≤5% nodes of cold solve) | `run_symmetry_tt.sh` self-test — 7 variants, 1 node each |
| (j) | Sym-tt speedup measurable | `run_symmetry_tt.sh` bench — 91.1% node reduction, 2.35× |
| (k) | Book builder DFS + TT correctly enumerates all positions | `book_builder.py` progress logs; spot-check against live solver |
| (l) | StudentAgent falls back gracefully when book missing | No crash with ``checkpoint_path=None`` |

A useful sanity anchor for any future validation: 6×6 Othello is strongly solved
and is a **second-player win, 20–16 (+4 margin)** under perfect play, so the
initial position has value −4 for the side to move.

---

## Maintenance — how to extend safely

The layering is the maintenance contract. `bitboard6.hpp`, `bindings.cpp`,
`solver_backend.py`, `setup.py`, `symmetry.hpp`, `symmetry.py`,
`symmetry_test.cpp`, and `symmetry_bench.cpp` are frozen: new work
`#include`s / imports them and calls into their public API, but does not edit
them. `solver.hpp` is modified only by step 6 (symmetry-aware TT); further
changes require the same justification level. If a change seems to require
editing a frozen file, that is a signal to wrap it from the outside instead —
the frozen files are differential-tested, and re-touching tested code
reintroduces risk for no gain.

`solver_test.cpp` and `differential.py` may be **extended additively** when a new
step needs a new mode or subcommand (this is how `--sweep`'s repeat argument and
the `project` subcommand were added), but the existing regressions must stay
green. Concretely, after any change, `run_solver.sh`, `run_measure_first.sh`,
`run_bindings.sh`, and `run_symmetry_tt.sh` must still pass with the same
corpora; that is the guardrail that catches accidental breakage.

Determinism is part of the contract throughout: the Zobrist seed is fixed, corpus
seeds are fixed, and builds are reproducible. Only wall-clock timing columns are
allowed to vary between runs on the same machine.

When adding a step, follow the established shape: a small focused source file, an
extension to the harness if needed, and a `run_*.sh` driver in the same style
that compiles clean, gates on correctness *before* trusting any measurement, and
exits non-zero on any failure.

---

## Roadmap (next steps)

Steps 1–7 are complete; the only remaining work is step 8 (contingent on
measure-first projections):

**Step 5a (done)** — **D4 symmetry canonicalization + base-3 packing** (`symmetry.py`):
precomputed D4 permutation tables, collision-free base-3 key encoding, and
self-verification against the solver (value invariance under all 8 symmetries).

**Step 5b (done)** — **Offline book builder** (`book_builder.py`) consuming
`symmetry.py` for keying, dumping sorted `uint64` key / `uint8` move arrays,
and the runtime `StudentAgent` (`student_agent.py`) that consumes them.
The reproducible driver is `run_build_book.sh`.

**Step 6 (done)** — **Symmetry-aware TT** (see `Doc/promts/step6_symmetry_tt.md`):
canonicalize before hashing so all 8 D4 variants of a position map to the same
TT slot. Measured speedup: 91.1% node reduction, 2.35× wall-clock speedup
(50 midgame positions × 8 variants). The canonicalized `negamax` is integrated
into `solver.hpp` and toggleable via `set_sym_tt(false)` for benchmarking.

**Step 7 (done)** — **Validation** — Feinstein perfect-play line reproduced
move-by-move through `OthelloEnv`; solver verified against the 33-ply corpus:
21 shallow positions (≤20 empties) pass exact-solve diff + cross-mode invariants,
2 deep-feasible positions (21–22 empties) pass WLD sign check. The D4 transform
(t=1, 90° CW) was determined from fixed initial grids (no replay dependency);
the 2×2 centre `[B,W;W,B]` has a D4 stabilizer of order 4, creating a 4-way
{t=1,3,4,5} ambiguity — t=1 hardcoded for determinism. See
`gen_feinstein_corpus.py` and `run_feinstein_check.sh`.

**Step 8** — **Multicore and endgame specialization**, only if the projected full
solve remains too slow single-threaded.

---

## Glossary

**Mover's frame** — `(me, opp)` masks from the perspective of the side to move.
**WLD** — win/loss/draw; the *sign* of the solved value, ignoring margin size.
**`E_exact`** — the deepest position (in empty count) the live solver can solve to
terminal within the per-move time budget; the book covers everything shallower
than this (more empties).
**Empties** — number of empty cells; the project keys everything on this rather
than ply, because passes make ply unreliable.
**Differential test** — comparing the code under test against an independent
implementation (the oracle) over a corpus, so a bug in one cannot hide a bug in
the other.
