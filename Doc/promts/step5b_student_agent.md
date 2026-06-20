# Step 5b: Offline Book Builder + StudentAgent

Build the opening book and the runtime tournament agent. All prerequisites are done and available.

## Current state (what you inherit)

| Step | What | Status |
|------|------|--------|
| 1 | Bitboard core (`bitboard6.hpp`) | frozen |
| 2 | αβ solver + Zobrist TT (`solver.hpp`) | **symmetry-aware TT integrated** |
| 3 | Measure-first sweep (`run_measure_first.sh`) | done |
| 4 | pybind11 bindings + Python fallback (`solver_backend.py`) | frozen |
| 5a | D4 symmetry canonicalization (`symmetry.hpp`, `symmetry.py`) | frozen |
| 5b | Book builder + StudentAgent | **← this step** |
| 6 | Symmetry-aware TT | done, merged into `solver.hpp` |

### Key improvement from step 6

The solver now canonicalizes every position at negamax entry. All 8 D4 variants of a position map to the same TT slot. Measured: **91.1% node reduction, 2.35× wall-clock speedup** (50 midgame positions × 8 variants). This means the book build — which will issue millions of solve calls — is significantly faster, and `E_exact` may rise from 20 to 22+ empties (pending re-measurement with sym_tt on via `run_measure_first.sh`).

## What you need to build

### 1. `book_builder.py`

Python script that:

- Starts from the standard 6×6 opening position (2 me + 2 opp in the centre; initial me = `0x0000001818000000`, initial opp = `0x0000002424000000` for the white-frame and black-frame passes)
- Runs a **two-pass recursive DFS** (agent = player 1, then agent = player 2) over all reachable my-turn positions with `empties > E_exact`
- At each my-turn node: canonicalize → pack_key → solve with `solver_backend.solve_wld` (narrow window, fast) → store best move in canonical frame
- Uses `symmetry.canonicalize(me, opp)` and `symmetry.pack_key(me, opp)` from `solver_backend` (re-exported from `symmetry.py`)
- The **TT persists across the entire build** (never cleared between passes) — the Zobrist seed is fixed, so all solved positions accumulate in the TT across the whole run
- Dumps the book as two sorted **parallel arrays**:
  - `keys`: `uint64` canonical base-3 keys (sorted ascending)
  - `moves`: `uint8` best moves in canonical frame (0..35, or 36 = pass)
- Saves with `np.savez_compressed` or equivalent binary format

**Key constants:**

```python
E_exact = 20          # confirmed: 20 empties clears in 12.5 s on baseline
                      # may increase to 22+ with sym-tt — use `run_measure_first.sh`
                      # to confirm if desired
PASS = 36
CELLS = 36
FULL = (1 << 36) - 1
```

**Book size estimate:** ~10⁶–10⁷ entries × 9 bytes ≈ 9–90 MB.

### 2. `student_agent.py`

Implements the competition interface exactly:

```python
class StudentAgent:
    def __init__(self, board_size=6, checkpoint_path=None):
        pass

    def select_action(self, observation) -> int:
        pass
```

**`select_action` logic (3 tiers):**

1. **Book lookup** — canonicalize the board → `pack_key` → `np.searchsorted` in loaded keys array → if hit, `inverse_transform(stored_move, sym_t)` → verify it's in `legal_actions` → return it
2. **Live solve** — if miss and `empties ≤ E_exact`, call `solver_backend.Solver.solve_exact` (or `solve_wld` for speed), use the returned best move. Time-guard at ~13 s to avoid timeout forfeits.
3. **Safety fallback** — if anything fails (no book loaded, time exceeded, book miss below E_exact), return a heuristic move: prefer corners, then edges, then max-flips. Never return an illegal action.

**Observation format** (per competition spec):
```python
observation = {
    "board":          6×6 array,   # +1 = me, -1 = opp, 0 = empty
    "board_abs":      ...,
    "current_player": int,
    "legal_actions":  [int, ...],  # MUST choose from this
    "pass_action":    36,
    "board_size":     6,
    "turn_count":     int,
}
```

**Imports the solver via `solver_backend`** (try C++ → fall back to pure Python). Never imports `othello_cpp` directly.

### 3. `run_build_book.sh`

Reproducible driver (styled after `run_solver.sh`):

```
0. Compile anything needed (check C++ solver_tt_test still compiles clean)
1. Build the book → print entry count + file size
2. Verify the 20–16 second-player win: book entry for initial position (agent=player 2) must exist and lead to +4 margin
3. Spot-check: re-solve 100 random book entries, verify stored move is optimal
4. Self-play sanity: StudentAgent vs random opponent, 10 games, agent never loses
5. Confirm baseline regressions: `run_solver.sh` and `run_symmetry_tt.sh` still pass
```

## Frozen files you import but do NOT edit

| File | What it provides |
|------|-----------------|
| `bitboard6.hpp` | `gen_moves`, `apply_move_cell`, `count`, `legal_actions`, `is_terminal`, constants `N`, `CELLS`, `FULL`, `PASS` |
| `solver.hpp` | `solver::Solver` with sym-tt (canonicalize before hashing, toggleable) |
| `symmetry.hpp` / `symmetry.py` | `canonicalize(me,opp)` → `(canon_me,canon_opp,transform)`, `pack_key`, `inverse_transform`, `apply_symmetry` |
| `solver_backend.py` | Try-import wrapper: `Solver`, `gen_moves`, `legal_actions`, `apply_move`, `is_terminal`, `count`, `BACKEND`, plus re-exports `pack_key`, `canonicalize`, `inverse_transform` from symmetry |
| `bindings.cpp` | pybind11 FFI (frozen) |

## Acceptance criteria

- `run_build_book.sh` exits 0, prints `BOOK BUILD COMPLETE` with entry count and size
- Book spot-check: 100 random entries verified (stored move is optimal)
- StudentAgent can be instantiated with the book file, plays legal moves
- Agent wins every self-play game vs random opponent (from either colour)
- Baseline regressions: `run_solver.sh` and `run_symmetry_tt.sh` still pass

## Open items (need professor confirmation)

1. **Per-move time limit** — currently assumed 15 s. This sets `E_exact`. If different, re-derive from `run_measure_first.sh` output.
2. **Search agent vs RL requirement** — the competition brief mentions "train using Deep Q-Learning or another RL approach". If the 8 base points require a trained component, the book agent may need a token RL wrapper.
3. **Tournament OS/arch** — affects shipping the compiled `.so`/`.pyd`.

## Reference

Detailed plan with rationale: `Doc/othello_6x6_book_plan.md`
Previous step 5 prompt (superseded): `Doc/promts/step5andTOOMUCH_prompt.md`
Latest README with all metrics: `Doc/README.md`
