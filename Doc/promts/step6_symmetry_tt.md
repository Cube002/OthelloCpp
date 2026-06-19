# Step 6: Symmetry-Aware Transposition Table (TT)

**Goal:** Make the solver's TT recognize symmetric positions as the same node,
so solving one position fills the cache for all 8 D4 variants. This converts
the ~2× node cost of canonicalization into a massive pruning win.

---

## Why this works

The current TT assigns each `(me, opp)` a unique Zobrist hash. Two symmetric
positions P and P' (e.g. a board and its 90° rotation) have **different masks
and different hashes**, so the TT re-solves P' even though P fills the same
slot. By canonicalizing every position **before** hashing, all 8 symmetric
variants map to the same TT entry:

```
P ──canonicalize──→ C ──Zobrist──→ hash[C]   ← all 8 variants hit here
P' ──canonicalize──→ C ──Zobrist──→ hash[C]   ← same slot
```

Cost: ~844 ns per node for canonicalize + pack_key (measured, step 5a).
Benefit: a TT hit prunes an entire subtree (10–1000+ nodes). Break-even is
~2 node-equivalents per visit → pure gain after a single hit.

---

## Files to edit

### `solver.hpp` — the only substantive change

Add `#include "symmetry.hpp"` and modify `negamax` to canonicalize before TT.
The public API (`solve_exact`, `solve_wld`, `Solver` class) stays identical —
callers don't change.

**What changes inside `negamax`:**

1. At function entry, compute canonical form:
   ```cpp
   auto [canon_me, canon_opp, sym_t] = sym::canonicalize(me, opp);
   ```

2. Replace `hash_pos(me, opp)` with `hash_pos(canon_me, canon_opp)`.

3. Replace TT slot comparisons:
   ```cpp
   // OLD:
   if (e.flag != B_NONE && e.me == me && e.opp == opp) { ... }
   // NEW:
   if (e.flag != B_NONE && e.me == canon_me && e.opp == canon_opp) { ... }
   ```

4. When retrieving `tt_move`, transform from canonical frame → current frame:
   ```cpp
   // OLD:
   tt_move = e.best_move;
   // NEW:
   int tt_move_canon = e.best_move;
   tt_move = (tt_move_canon >= 0)
             ? sym::inverse_transform(tt_move_canon, sym_t)
             : -1;
   ```

5. When storing, transform best_move from current frame → canonical frame:
   ```cpp
   // OLD:
   slot.best_move = static_cast<int8_t>(best_move);
   // NEW:
   slot.best_move = (best_move >= 0)
                    ? static_cast<int8_t>(sym::PERM[sym_t][best_move])
                    : static_cast<int8_t>(-1);
   ```

6. Replace slot position storage:
   ```cpp
   // OLD:
   slot.me = me;   slot.opp = opp;
   // NEW:
   slot.me = canon_me;   slot.opp = canon_opp;
   ```

7. In the replace-by-depth condition, compare `canon_me`/`canon_opp`:
   ```cpp
   (slot.me == canon_me && slot.opp == canon_opp)
   ```

**Files that stay frozen (do NOT touch):**
- `bitboard6.hpp`
- `symmetry.hpp`, `symmetry_test.cpp`, `symmetry_bench.cpp`, `symmetry.py`
- `bindings.cpp`, `setup.py`
- `solver_backend.py` (Solver API unchanged)
- `differential.py`, `environment.py`, `minimax_agent.py`

---

## Files to create

### `solver_tt_test.cpp` — verification + speedup benchmark

A standalone driver that proves symmetry-aware TT works and measures the gain.

**Mode 1: `--sym-tt-self-test`** (correctness gate)
1. Generate 1 random midgame position (12–20 empties).
2. Solve it → record value and TT-fill state.
3. Generate all 7 symmetric variants.
4. Solve each variant WITHOUT clearing the TT.
5. Assert that each variant returns the **same value sign** as the original.
6. Assert that each variant uses **≤ 5% of the nodes** of the original
   (proving the TT hit fired for the symmetric variants).

**Mode 2: `--sym-tt-bench N`** (speed measurement)
1. Generate N random positions (12–20 empties).
2. For each position, generate all 8 symmetric variants → 8×N total solves.
3. Time the set with symmetry-aware TT (cold → fill → hit).
4. Time the same set with symmetry-off (via `Solver.set_use_tt(false)` or a
   toggle that disables canonicalization before hashing).
5. Print node savings and speedup ratio.

**Mode 3: `--sym-tt-diff positions.txt`** (value correctness, mirroring
`solver_test --diff`)
1. For each `id me opp` line, solve with symmetry-aware TT.
2. Emit `id VALUE margin` — byte-identical format for diffing against the
   Python oracle (same as `solver_test --diff`).
3. Also emit a `# nodes_saved` column so the diff shows the TT benefit.

---

### `run_symmetry_tt.sh` — reproducible driver

Styled after `run_solver.sh` / `run_measure_first.sh`:

```
0. Compile solver_tt_test.cpp (must be clean under -Wall -Wextra -Wpedantic)
1. --sym-tt-self-test            (correctness gate)
2. --sym-tt-diff on a shallow corpus, diff against oracle (value correctness)
3. --sym-tt-bench 200            (speed measurement, 200 positions × 8 variants)
4. Summary table
```

Deterministic (fixed seeds for corpus and RNG). Any failure exits non-zero.

---

## Implementation notes

### Where canonicalize should live

Canonicalize should be called **once per negamax entry**, at the very top.
The existing negamax signature stays `negamax(me, opp, alpha, beta)` — but the
body works with `canon_me, canon_opp` for all TT operations. The `me, opp`
parameters are still used for:
- `gen_moves(me, opp)` — move generation (no change needed, we still use the
  actual board, not the canonical one)
- `bb6::apply_move_cell(me, opp, mv, ...)` — applying the move (no change)
- Terminal / forced-pass detection — no change

Only TT-related operations use the canonical form.

### Zobrist hash

The existing `hash_pos` function XORs `zob_[cell][0/1]` for each set bit in
`me`/`opp`. Calling `hash_pos(canon_me, canon_opp)` naturally produces the
same Zobrist key for any symmetric variant because the canonical positions are
identical. No changes to `zob_[]` or `hash_pos()`.

### Move uniqueness after inverse-transform

When `inverse_transform(tt_move_canon, sym_t)` maps the stored canonical move
back to the current frame, the result is guaranteed to be a legal placing move
for this position — because the entire legal-move set is D4-symmetric. No
additional legality check is needed for ordering (the ordering code already
only searches the candidate list).

### Replace-by-depth

The replace-by-depth proxy (`empties` count) is unchanged — symmetric positions
have the same number of empty squares, so the depth metric is consistent.

### Best_move = -1 sentinel

The `-1` sentinel for "no best move known" stays as-is. The transform check
`if (tt_move_canon >= 0)` guards against applying inverse_transform to -1.

### Toggling symmetry for measurement

To measure speedup, the test needs a way to **disable** symmetry-aware TT
while keeping the TT itself on. Add a `bool sym_tt_` member to `Solver`:

```cpp
bool sym_tt_ = true;   // set_sym_tt(false) restores old behaviour
void set_sym_tt(bool on) { sym_tt_ = on; }
```

When `sym_tt_ == false`, the solver falls back to the original behaviour
(hash the raw `me, opp` without canonicalization). This is useful only for
benchmarking; the production book builder always runs with it enabled.

---

## Acceptance criteria

| Bar | Property | How checked |
|-----|----------|-------------|
| (a) | Symmetry-aware TT preserves value correctness | `--sym-tt-diff` output == oracle on shallow corpus |
| (b) | All 8 symmetric variants of a position hit the TT | `--sym-tt-self-test`: nodes ≤ 5% of cold solve for variants |
| (c) | Speedup is measurable (≥2× on symmetric-rich sets) | `--sym-tt-bench`: compare nodes with sym_tt on vs off |
| (d) | Deterministic: same seed → same values and nodes | Re-run check in `run_symmetry_tt.sh` |
| (e) | Non-symmetric positions unaffected (correctness) | Existing `run_measure_first.sh` still passes |

---

## Expected speedup magnitude

The gain depends on how many symmetric positions the search encounters. In
practice:

| Scenario | Est. node reduction | Why |
|----------|-------------------|-----|
| Opening (30+ empties) | 2–4× | Many symmetric branches; TT size is the bottleneck |
| Midgame (14–22 empties) | 4–8× | Dense tree with frequent symmetry rediscovery |
| Endgame (≤12 empties) | 1–2× | Few nodes total; less overlap; canonicalization overhead dominates |

The 8-way symmetry means the upper bound is 8× (each variant found once,
reused for 7 others). In practice, the TT also drops old entries due to
replace-by-depth, so the real gain is lower but significant.

The canonicalization cost (~844 ns/visit) adds roughly 2 solver-node-equivalents
to every visited node. Against a 4–8× node reduction, this is negligible.

---

## Relationship to other steps

- **Depends on:** `symmetry.hpp` (step 5a — the canonicalize/inverse_transform API)
- **Used by:** step 5b (book builder — gets faster TT for solving the midgame)
- **Measured by:** step 3 (new `E_exact` measurement with symmetry TT on —
  expect higher empties-count reachable in the time budget)
