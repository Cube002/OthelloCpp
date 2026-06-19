# 6×6 Othello — Opening-Book + Exact-Solver Agent: Implementation Plan (v1)

**Purpose of this document.** Standalone spec to build the first working version of a strong 6×6
Othello tournament agent, with no dependency on prior conversation or external files. Hand this to
an implementation session as-is.

---

## 0. Goal & strategy in one paragraph

We build a near-perfect 6×6 Othello agent by combining (a) a **precomputed opening book** that stores
the game-theoretically optimal move for every reachable "my-turn" position above an empty-count
threshold `E_exact`, with (b) an **exact endgame solver** that solves any position with `≤ E_exact`
empties to the terminal during play. If the book reaches the depth where the live solver can take
over, there is **no heuristic middle** and play is perfect (modulo the solved result below). The book
is computed once, offline. During the tournament the agent only looks up moves and runs the exact
solver — it never trains.

**Solved-game facts (use as correctness oracle):**
- 6×6 Othello is *strongly solved*. Perfect play → **second player (White) wins 20–16** (+4 margin).
- The initial position (first player to move) therefore has game value = **loss, 16–20**, for the side to move.
- Consequence: the agent can be *forced* to win only when it is the **second** player. As first player it
  cannot beat a perfect opponent (best is the 16–20 loss). Against imperfect opponents it wins from either side.
- A published perfect-play line exists (Feinstein's 6×6 solution; mirrored at the Nottingham maths pages /
  originally stored at Paderborn). Use it to validate the solver line-by-line.
- Historical cost anchor: "simple minimax programs" solved 6×6 in **< 100 hours on 1990s hardware** by
  near-brute-force over ~**3.6×10¹² positions**. Modern bitboard + transposition-table + symmetry +
  multicore makes this an **hours-scale** job. Do not take 100h as a current estimate.

---

## 1. Fixed competition interface (must match exactly)

Submission must define `class StudentAgent` instantiated and called as:

```python
agent = StudentAgent(board_size=6, checkpoint_path="model_file")
action = agent.select_action(observation)   # returns one int
```

Required methods: `__init__(self, board_size, checkpoint_path=None)` and
`select_action(self, observation) -> int`.

**Observation dict** (per turn):
```
observation = {
  "board":          board,           # N×N, RELATIVE to side-to-move: +1 = me, -1 = opponent, 0 = empty
  "board_abs":      board_abs,       # absolute board (not needed by us)
  "current_player": current_player,
  "legal_actions":  legal_actions,   # list of legal ints; ALWAYS choose from this
  "pass_action":    pass_action,     # == board_size*board_size  (== 36 for 6×6)
  "board_size":     board_size,      # 6
  "turn_count":     turn_count,
}
```

**Action encoding** (6×6): action `a ∈ {0..35}` is a board cell with `row = a // 6`, `col = a % 6`.
Action `36` = **pass**, legal only when no placing move exists.

**Hard rules:** the returned action MUST be in `legal_actions` (an illegal action = automatic loss).
No manual input, no excessive printing, no rule modification, no training during the tournament.
Because the board is given relative to the side to move, **side-to-move is implicit** — every position
the agent sees is "me to move." This is what lets a single book serve both colours.

**Open items to confirm with the professor before the offline run:**
1. The actual **per-move time limit** (the PDF specifies none; 15 s is our assumption). This sets `E_exact`.
2. Whether a **search/book agent satisfies the minimum-requirements grade** (the brief mentions
   "train using Deep Q-Learning or another RL approach"). The competition rewards strength regardless,
   but the 8 base points may be gated on an RL/"trained" component. If so, frame the book as a learned
   policy / solved value function, or bolt on a token RL element.
3. Tournament machine **OS/arch** (affects shipping a compiled extension — see §9 R2).

---

## 2. Empirical anchors (measured on the target laptop; pure Python, no TT, 2 cores)

Hardware available: 24-core CPU, RTX 5070 (12 GB). Offline budget: ideally 1–2 days, max 1 week.

| Stage | Empties | Result | Time | Notes |
|---|---|---|---|---|
| Endgame | 10 | exact solve | 0.16 s | |
| Endgame | 12 | exact solve | 0.97 s | |
| Endgame | 14 | exact solve | 3.9 s | ~157k nodes at final depth |
| Midgame | 20 | **failed** in 15 s | — | could not finish depth 13/20 |
| Opening | 32 | **failed** in 15 s | — | reached depth 12/32 |

Observed node rate: **~70k–100k nodes/s** (pure Python, **TT disabled**). Take-aways:
- Pure-Python live solving caps at **~14–16 empties** in 15 s. A 15-ply book frontier sits at **17 empties**,
  which pure Python cannot bridge → this is the central risk (§9 R1). Fix: compiled solver used at runtime too.
- The midgame (~20–26 empties) is the bottleneck, not the endgame. Optimize ordering + TT there.
- Effective endgame branching is low (mobility shrinks as the board fills), which is why 14 empties is
  only ~10⁵ nodes. This is why the offline full solve is far cheaper than the raw 3.6×10¹² state count.

---

## 3. Architecture decision: ONE solver, two uses

Build the search engine **once in C++** (expose to Python via **pybind11**). Use it for:
- **Offline:** the book builder (solve to terminal, dump optimal moves for the shallow region).
- **Online:** the runtime endgame solver inside `StudentAgent.select_action`.

This collapses the "three phases" into two: **book lookup** → **exact live solve**. The heuristic middle
disappears *iff* the live solver reaches the book frontier within the time budget. Set:

```
E_exact = (max empties the compiled solver clears within the time budget, measured)
book covers all my-turn positions with empties > E_exact
```

Key everything on **empty count**, never on ply (passes decouple ply from empties). The book is a
position→move map; passes are handled naturally because a pass simply leads to another keyed position.

Provide a **pure-Python (or Numba) fallback solver** so the agent still runs if the compiled extension
fails to load on the tournament machine (it will play slightly weaker but never illegally).

---

### 3.1 Cross-platform build strategy (binary portability)

The book *data* (sorted uint64/uint8 arrays, §6) is fully portable — plain bytes,
loaded with numpy on any OS. The compiled C++ extension is NOT: a pybind11 module
built in WSL produces a Linux `.so`, which will not import on native Windows Python
(different ABI/binary format from the `.pyd` Windows needs). Since the grading
machine's OS is unconfirmed (§1, open item 3), this is treated as a near-certain
issue, not an edge case.

**Strategy: build both, ship both, try-import with fallback.**

1. Write the C++ solver core in **portable C++** — no GCC/Clang-only builtins.
   Specifically: avoid `__builtin_popcountll`, `__builtin_clzll`/`ctzll` etc. directly;
   wrap popcount/bitscan behind a small platform shim (`#ifdef _MSC_VER` →
   `__popcnt64`, `_BitScanForward64`/`_BitScanReverse64`; else → the GCC/Clang
   builtins). Decide this *before* writing the bitboard core (§10 step 1) — retrofitting
   later means re-touching already-tested code.
2. Compile the same source twice from two toolchains:
   - WSL/Linux: g++ via CMake or `pip install .` → produces `solver*.so`
   - Native Windows: MSVC (Visual Studio Build Tools, C++ workload) via the same
     CMake/setup.py → produces `solver*.pyd`
3. Ship both compiled artifacts alongside the Python package. At import time, try
   the compiled extension; on `ImportError` (wrong platform, missing, corrupted),
   fall back to the pure-Python/Numba solver already specified in §3 and §9 R2.
   The agent must never crash or fail to move because of this — fallback is silent
   and logged, not fatal.
4. Validate both binaries against the *same* test positions used in §10 steps 1–3
   (bitboard differential tests, αβ/TT WLD agreement) before trusting either one
   in the offline book build or at runtime. A binary that compiles but disagrees
   with the Python oracle is worse than no binary (silent wrong answers vs. a
   slower but correct fallback).

This replaces "ship a prebuilt wheel for [confirmed platform]" in R2 with a
build-both default, since platform confirmation (§1 item 3) may not arrive in time.
---

## 4. Optimizations, ranked, with v1 verdicts

| # | Technique | What it buys | v1? |
|---|---|---|---|
| 1 | **Bitboards**: two 36-bit masks (`my`, `opp`) in `uint64`; bitwise move-gen + flips. **Use 6×6 shift/edge masks** (shift 6 vertical, 5/7 diagonal, with column-edge guards — NOT 8×8 constants) | 100–1000× over list/array boards | **ESSENTIAL** |
| 2 | Negamax + **alpha-beta**, narrow **win/loss/draw (WLD)** window | core; narrow windows prune hard | **ESSENTIAL** |
| 3 | **Transposition table** (Zobrist key, fixed size, replace-by-depth; store value, bound flag, best move). *Currently absent — biggest single gain.* | 5–50× in midgame | **ESSENTIAL** |
| 4 | **Move ordering**: TT-move first → mobility / "fastest-first" (minimize opponent mobility) → corner priority → parity in endgame | drives αβ toward b^(d/2); multiplies TT value | **ESSENTIAL** |
| 5 | **Symmetry canonicalization** (D4, 8 transforms) on TT keys and book keys | up to 8× fewer distinct positions; smaller book, more TT hits | **ESSENTIAL** (cheap: precompute 8 cell permutations) |
| 6 | **WLD solve** (sign of result only) for the book; exact disc-margin only as optional tiebreak (prefer larger winning margin → more robust vs imperfect opponents) | large | **ESSENTIAL** (margin pass optional) |
| 7 | **Endgame leaf specialization** (≤ ~10 empties: drop TT, iterate an empty-square list, parity-based ordering, fast disc count) | 2–5× on the deepest, most numerous nodes | **HIGH** (v1 or v1.5) |
| 8 | **Simple multicore**: farm independent *opponent* subtrees across cores, per-worker TT (no sharing) | up to ~#cores | **HIGH** if single-thread > ~6h; else defer |
| 9 | Lockless **shared TT** across threads | larger multicore gain | **DEFER (v2)** |
| 10 | **NegaScout / PVS** | ~1.1–1.5× over αβ w/ good ordering | OPTIONAL |
| 11 | **Iterative deepening** | needed for the *runtime* (anytime under a time cap); NOT for the offline exact solve (go straight to full depth, narrow window) | **runtime path only** |
| 12 | **GPU** (RTX 5070) | negative — αβ is control-flow-divergent + pointer-chasing | **SKIP** |
| 13 | Retrograde endgame database | alternative paradigm, complex indexing | **SKIP v1** |
| 14 | MultiProbCut / selective search | only for non-exact heuristic play | **NOT NEEDED** (we solve exactly) |

---

## 5. Offline book-build algorithm

Two passes (covers being player 1 and player 2), merged into one map. At "my" nodes keep only the best
move; at "opponent" nodes recurse **all** moves (coverage — the opponent may play anything). Below the
threshold, just value the position; do not store (the runtime re-solves it).

```
# Shared transposition table persists across all solve() calls.
def book_value(pos, am_i_to_move):
    if terminal(pos):                      return terminal_wld(pos)        # +1 win / 0 draw / -1 loss (my POV)
    if empties(pos) <= E_exact:            return solve(pos)               # full αβ to leaves, prunes freely, uses TT
    moves = legal_moves(pos)               # includes forced pass if none
    if am_i_to_move:
        best_v, best_m = -INF, None
        for m in moves:                                                    # may order moves; keep best only
            v = book_value(apply(pos, m), next_to_move_after(pos, m))
            if v > best_v: best_v, best_m = v, m
        book[canonical_key(pos)] = inverse_sym_move(best_m, sym_of(pos))   # store my-turn positions only
        return best_v
    else:  # opponent to move
        worst_v = +INF
        for m in moves:                                                    # recurse ALL — no pruning here
            worst_v = min(worst_v, book_value(apply(pos, m), ...))
        return worst_v

# Pass 1 (agent = player 1): book_value(initial, am_i_to_move=True)
# Pass 2 (agent = player 2): book_value(initial, am_i_to_move=False)
# Merge maps (overlaps are consistent: optimal move is a pure function of the position).
```

Notes:
- All the compute lives inside `solve()` below `E_exact`; that's where full αβ + TT + ordering apply.
  Not pruning at the shallow opponent nodes costs almost nothing (the shallow region is tiny).
- DFS uses bounded memory (TT + recursion stack); the full tree is never held. Book pairs are emitted
  as the recursion unwinds.
- `solve()` must distinguish a proven value from a pruned bound. To guarantee the *best move* is known at
  every stored node, `book_value` evaluates each candidate explicitly (above) rather than reading moves
  out of a single global αβ pass (which only proves the root move).
- Handle **passes** and **double-pass termination** explicitly in `legal_moves`/`terminal`.

---

## 6. Storage format

- **Key:** canonical relative board packed into a single `uint64` via **base-3** (each cell ∈ {empty, me, opp};
  3³⁶ ≈ 1.5×10¹⁷ < 2⁶⁴ ≈ 1.8×10¹⁹). Side-to-move is implicit. Base-3 is collision-free — correct for the book.
  (For the *TT*, use Zobrist hashing instead — faster; tolerate/verify rare collisions.)
- **Value:** best move as `uint8` (0..35, or 36 = pass).
- **On disk / in memory:** two parallel **sorted** arrays (`uint64` keys, `uint8` moves); look up at runtime
  with binary search (`np.searchsorted`). **Do not use a Python dict** — per-entry overhead (~100 bytes)
  blows memory at millions of entries.
- **Size estimate:** book ≈ number of reachable my-turn positions with empties > `E_exact`. Order ~10⁶ (up to
  ~10⁷ if branching is high), × 9 bytes ≈ **9–90 MB**. Comfortable.
- `checkpoint_path` points to this file; `StudentAgent.__init__` memory-maps / loads the arrays.

---

## 7. Runtime agent logic (`select_action`)

```
1. If legal_actions == [pass_action]: return pass_action.
2. Build bitboard from observation["board"] (relative: +1 me, -1 opp, 0 empty).
3. Canonicalize position (record which of the 8 D4 transforms was applied).
4. Binary-search the canonical key in the book.
     - hit  -> map stored move back through the INVERSE transform; verify it ∈ legal_actions; return it.
5. Miss (empties <= E_exact): call compiled solve() with iterative deepening + a time guard
   (stop ~2 s under the limit, e.g. 13 s of a 15 s budget). Map move back; verify legal; return.
6. Safety fallback (compiled solver unavailable / time exceeded / any error):
   return a heuristic legal move (e.g. max flips with corner bias), never illegal.
```

If the book truly covers everything down to `E_exact` and the solver reaches `E_exact` in time, step 5
is exact and step 6 never fires in normal play.

---

## 8. Offline build-time estimate + MEASURE-FIRST protocol

**Headline:** with techniques 1–6 in C++ on 24 cores, expect the full 6×6 solve in **tens of minutes to a
few hours**; budget up to **~1 day** for an untuned first version. The 15-ply book is negligible on top.
**1–2 days is feasible; 1 week is ample.** Do NOT launch the multi-hour run before the de-risking step:

**Measure-first (do this before committing):**
1. Implement bitboards + αβ + TT + basic ordering (techniques 1–5).
2. Solve a sweep of empties: 18, 20, 22, 24 (exact WLD). Record nodes and nodes/s.
3. Extrapolate node count per added ply (expect ~2–3× per ply in the midgame; *less* near the endgame
   because branching collapses). Project to 30–32 empties.
4. `projected_time = projected_nodes / (nodes_per_sec_per_core × cores_used)`.
   - If single-thread projection > ~6 h → enable technique 8 (multicore).
   - If still too slow → improve move ordering (highest leverage), then lower `E_exact` target
     (shallower book is still strong; only the perfection guarantee weakens).
5. Also measure **`E_exact`** directly: largest empties the compiled solver clears within the confirmed
   per-move limit. This fixes the book depth (`book covers empties > E_exact`).

A correctly ordered αβ+TT proof tree is far below the 3.6×10¹² raw state count, which is why hours is
realistic; a *badly* ordered first cut can inflate nodes 10–100×, which is why measuring is mandatory.

---

## 9. Risks & mitigations

- **R1 (primary): runtime solver too slow to bridge the book frontier.** Pure Python caps ~14–16 empties/15 s;
  a 15-ply book frontier is 17 empties. → Ship the **compiled solver at runtime** (pybind11); set book depth
  from the *measured* `E_exact`. Pushing the book deeper instead is not viable (size grows ~b² per 2 plies:
  ply 15→19 ≈ ×1000s → hundreds of GB).
- **R2: compiled extension won't load on the tournament machine** (OS/arch mismatch).
  → See §3.1: build both Linux and Windows binaries from portable C++ (no
  compiler-specific builtins), ship both, try-import with fallback to the
  pure-Python/Numba solver. Book + fallback still plays well above `E_exact`.
- **R3: unknown actual time limit.** → Confirm. A larger limit raises `E_exact` and shrinks the book; a tiny
  limit (≤1 s) forces a deeper book (expensive) or a faster solver — another reason to ship compiled.
- **R4: build overruns the week.** → Measure-first (§8); parallelize; prioritize midgame move ordering;
  lower `E_exact` target if needed.
- **R5: correctness bugs** (flips, passes, terminal detection, wrong 6×6 shift masks). → Unit-test move-gen
  against the existing Python implementation (already benchmark-validated); round-trip test base-3 pack/unpack;
  assert symmetry invariants; verify the solver reproduces the **20–16 second-player win** from the start and
  agrees with the published Feinstein perfect-play line.
- **R6: grading requires "trained" RL agent.** → Confirm acceptance of a search/book agent; reframe or add a
  token RL component if required.
- **R7: cannot force a win as first player** (6×6 is a second-player win). → Accept; irrelevant vs imperfect
  opponents.

---

## 10. v1 scope (build in this order)

1. **Bitboard core** (6×6 masks, move-gen, flips, pass, terminal, disc count) + unit tests vs the existing
   Python implementation.
2. **αβ WLD solver** + **Zobrist transposition table** + **move ordering** (techniques 1–5).
3. **Measure-first** sweep (§8); fix `E_exact`; confirm full-solve projection.
4. **pybind11 bindings** + Python fallback solver; verify import-fallback.
5. **Book builder** (§5), single-threaded first; **symmetry canonicalization**; dump sorted `uint64`/`uint8` arrays.
6. **Symmetry-aware TT** (technique 5 applied to the solver): canonicalize before TT hashing so all 8 D4 variants hit the same slot. Estimated 4–8× midgame speedup. See `Doc/promts/step6_symmetry_tt.md`.
7. **Validation**: reproduce 20–16; cross-check book entries against fresh live solves; self-play vs random/greedy.
8. Only if §8 says necessary: **multicore** (technique 8) and **endgame specialization** (technique 7).

**Defer to v2:** lockless shared TT, NegaScout/PVS, exact-margin tiebreak, GPU, retrograde DB.

---

## 11. Sources (for the build session to consult if needed)

- Solved result & cost anchor: Wikipedia "Computer Othello"; Eppstein CGT Othello page (Feinstein announcement).
- Published 6×6 perfect-play line (validation oracle): Nottingham maths Othello pages (Feinstein "6x6sol",
  "Amenor"); originally stored at Paderborn.
- Reference engines for technique details (bitboards, TT, ordering, endgame solver): Edax, WZebra, Logistello,
  NTest (open implementations widely available).
