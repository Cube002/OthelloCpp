# Step 5: Offline Book Builder + D4 Symmetry + StudentAgent

Build the opening book and the runtime tournament agent (plan §10.5, drawing on §4 technique 5, §5, §6, §7).

## What this step produces

1. **D4 symmetry canonicalization** — precomputed permutation tables that map any board position to its canonical (minimum-key) form under the 8 symmetries of the square. This shrinks the book 4–8× and gives more TT hits.
2. **Offline book builder** — recursive DFS that traverses all reachable positions with `empties > E_exact` (≥21), solves each "my-turn" node to find the optimal move, and dumps the result as sorted `uint64`/`uint8` arrays.
3. **`StudentAgent`** — the competition class: `__init__(board_size, checkpoint_path)` + `select_action(observation) -> int`. Does book lookup → live solve → heuristic safety fallback.
4. **`run_build_book.sh`** — reproducible driver that builds the book, validates it, and verifies the agent can load it.

## Frozen contract (do NOT edit these files)

These files are differential-tested and must stay byte-identical:

- `bitboard6.hpp` — bitboard primitives
- `solver.hpp` — negamax + αβ + Zobrist TT
- `bindings.cpp` — pybind11 FFI
- `solver_backend.py` — try-import surface (C++ or pure-Python fallback)
- `setup.py` — build config
- `solver_test.cpp` — C++ test harness (may be extended additively)
- `differential.py` — oracle/harness (may be extended additively)
- `environment.py` — independent oracle

New work imports these — it does not edit them.

## 1. D4 symmetry canonicalization

Build a symmetry module (either `symmetry.py` or inline in the book builder) that:

**Precompute cell permutation tables** (8 transforms × 36 cells):

```
0  identity        (r, c) -> (r, c)
1  rotate 90° CW   (r, c) -> (c, 5-r)
2  rotate 180°     (r, c) -> (5-r, 5-c)
3  rotate 270° CW  (r, c) -> (5-c, r)
4  reflect H       (r, c) -> (r, 5-c)
5  reflect V       (r, c) -> (5-r, c)
6  reflect D1      (r, c) -> (c, r)        \ main diagonal
7  reflect D2      (r, c) -> (5-c, 5-r)    / anti-diagonal
```

Each transform is a `list`/`array` of 36 ints: `perm[t][cell]` = destination cell under transform `t`.

**`canonicalize(me, opp)`** -> `(canon_me, canon_opp, transform_used)`:
- For each transform `t` in 0..7, apply the permutation to both masks:
  - Pack the 36-bit mask into a uint64 where bit `i` → bit `perm[t][i]`
  - Then pack `me` and `opp` into a single key value (the base-3 key is the most natural for book storage)
- Return the transform that produces the minimum key, and the transformed masks.

**`inverse_transform(move_cell, transform)`** -> `int`:
- Maps a stored move back through the inverse of the chosen symmetry transform.

**Base-3 key packing** (plan §6):
- Each cell ∈ {0 = empty, 1 = me, 2 = opp}
- Pack into uint64: `key = sum_{cell=0}^{35} state[cell] * 3^cell`
- Since 3^36 ≈ 1.5×10¹⁷ < 2⁶⁴, the key fits in a uint64 with zero collisions.
- Provide `pack_key(me, opp) -> int` and `unpack_key(key) -> (me, opp)`.

Note: The C++ solver's transposition table uses Zobrist hashing (already in `solver.hpp`). The symmetry canonicalization here is for the **book keys** (base-3 collision-free) and optionally for the TT (store/query under canonical form). For v1, apply it to the book only.

## 2. Offline book builder

Implement the recursive algorithm from plan §5 in Python, using `solver_backend` for the solve calls:

```
E_exact = 20   # confirmed: worst-case 20 empties clears in 12.5 s

book = {}   # canonical uint64 key -> uint8 best move

def book_value(me, opp, am_i_to_move):
    if is_terminal(me, opp):
        # return +1 (win), 0 (draw), -1 (loss) from mover's frame
        return terminal_wld(me, opp)

    empties = 36 - count(me | opp)
    if empties <= E_exact:
        return solver.solve_wld(me, opp)   # sign-only, narrow window, uses TT

    moves = legal_actions(me, opp)   # [0..35] or [PASS]
    if am_i_to_move:
        best_v, best_m = -2, None
        for m in moves:
            me2, opp2 = apply_move(me, opp, m)
            v = book_value(opp2, me2, False)   # swap turn
            if v > best_v: best_v, best_m = v, m
        canon_me, canon_opp, sym = canonicalize(me, opp)
        key = pack_key(canon_me, canon_opp)
        book[key] = inverse_transform(best_m, sym)   # store in canonical frame
        return best_v
    else:
        worst_v = +2
        for m in moves:
            me2, opp2 = apply_move(me, opp, m)
            v = book_value(opp2, me2, True)
            if v < worst_v: worst_v = v
        return worst_v
```

**Two passes**, merged:

```
# Pass 1: agent = player 1 (black)
init_me_p1  = bitboard for initial 2 black discs
init_opp_p1 = bitboard for initial 2 white discs
book_value(init_me_p1, init_opp_p1, am_i_to_move=True)

# Pass 2: agent = player 2 (white)
init_me_p2  = bitboard for initial 2 white discs  (now mover)
init_opp_p2 = bitboard for initial 2 black discs
book_value(init_me_p2, init_opp_p2, am_i_to_move=True)
```

**Key details:**
- The TT **persists across all `book_value` calls** — it is created once before pass 1 and never cleared until after pass 2. The same Zobrist seed from `solver.hpp` is used.
- At opponent nodes, recurse ALL moves with no pruning — the tree above `E_exact` is small (≤~2×10⁵ positions), so this is cheap.
- Handle **passes** naturally: `legal_actions` returns `[PASS]` when no placing move exists. A pass swaps the turn; a double-pass triggers terminal detection.
- WLD solve uses the narrow `[-1, +1]` window (fastest), not the full EXACT solver — this is what `solve_wld` does.
- The book only stores "my-turn" positions. Opponent-turn positions are never stored; they are re-solved during the search.
- After both passes, `book` contains the optimal move for every reachable my-turn position with `empties > E_exact`.

## 3. Storage format (plan §6)

Dump the book to two parallel **sorted** arrays:

```python
keys = sorted(book.keys(), ...)                          # uint64
moves = np.array([book[k] for k in keys], dtype=np.uint8) # uint8
```

Save with `np.savez_compressed` or a raw binary format. The file is loaded at agent init with `np.load` / `np.fromfile`.

**Lookup** at runtime: `idx = np.searchsorted(keys, canonical_key)`; if `keys[idx] == canonical_key`, return `moves[idx]`.

**Size estimate:** ~10⁶–10⁷ entries × 9 bytes ≈ 9–90 MB. Comfortable.

## 4. StudentAgent (plan §7)

Implement the competition interface:

```python
class StudentAgent:
    def __init__(self, board_size=6, checkpoint_path=None):
        # Load book from checkpoint_path
        # Set up solver (compiled if available, Python fallback otherwise)
        # Store E_exact, PASS constant, etc.

    def select_action(self, observation) -> int:
        # 1. If only pass is legal -> return pass_action
        # 2. Build bitboard (me, opp) from observation["board"]
        # 3. Canonicalize; compute base-3 key
        # 4. Binary-search in book:
        #      hit -> inverse-transform move; verify in legal_actions; return it
        # 5. Miss (empties <= E_exact):
        #      solve_wld() with time guard (~13 s)
        #      return move
        # 6. Safety fallback (any error, timeout, no book loaded):
        #      heuristic: max flips with corner/edge bias
        #      never return an illegal action
```

**Observation format** (per competition spec):
```python
observation = {
    "board":          board,           # 6×6, +1 = me, -1 = opp, 0 = empty
    "board_abs":      board_abs,       # absolute board (not needed)
    "current_player": current_player,
    "legal_actions":  legal_actions,   # list of ints; ALWAYS choose from this
    "pass_action":    36,
    "board_size":     6,
    "turn_count":     turn_count,
}
```

## 5. Verification

After building the book, verify:

1. **No missing positions**: For every my-turn position in the book's key set, the stored move, when applied, leads to an opponent position whose best response (re-solved with `solve_wld`) confirms the original value. Spot-check 100 random entries.

2. **20–16 second-player win**: The book entry for the initial position (agent=player 2 frame) should map to a move that eventually leads to +4 margin. Solve the position with the book's move and verify the solver returns a positive margin at the terminal.

3. **Self-play sanity**: Instantiate StudentAgent as both players, play 10 games against a random/greedy opponent. Agent should never lose and never make an illegal move.

4. **Book+agent size**: Print entry count and total file size.

## Files to create

- `book_builder.py` — recursive DFS + symmetry + base-3 packing + dump
- `symmetry.py` — D4 permutation tables, canonicalize, inverse_transform, base-3 pack/unpack (may be inlined into book_builder.py if preferred)
- `student_agent.py` — StudentAgent class
- `run_build_book.sh` — reproducible build + validation driver

## Files that may be extended additively

- `differential.py` — may add a `bookcheck` subcommand if useful for verification
- `solver_backend.py` — may add `pack_key`, `canonicalize` etc. if needed by StudentAgent (but keep the public surface clean)

## Acceptance criteria

- `run_build_book.sh` exits 0, prints `BOOK BUILD COMPLETE` with entry count and size
- Book spot-check: 100 random entries verified (stored move is optimal)
- StudentAgent can be instantiated with the book file, plays legal moves
- Agent wins every self-play game vs random opponent (from either colour)
- Baseline regressions still green: `run_solver.sh` and `run_bindings.sh` pass

## Key risks to watch

- **TT persistence and determinism**: The TT must persist across the entire book build (million-level solve calls) without corruption. The Zobrist seed is fixed. If the TT fills up, replacement should keep deeper/cheaper subtrees. Watch for memory blowup.
- **Pass handling**: A pass action (36) does not change the board masks, only swaps the mover. Ensure the book correctly stores and retrieves pass moves when that is the best action.
- **Base-3 encoding speed**: Packing/unpacking 36 cells per position is ~100 CPU ops. With ~10⁶ positions this is negligible; with ~10⁷ it's ~10⁸ ops (~0.1 s). Fine either way.
- **Book size**: If the book exceeds ~300 MB, something is wrong (expectation: 9–90 MB). Abort early.
- **E_exact boundary**: The condition is `empties > E_exact` for the book, `empties <= E_exact` for the solver. Off-by-one here means gaps or double-coverage. Test the boundary explicitly.
