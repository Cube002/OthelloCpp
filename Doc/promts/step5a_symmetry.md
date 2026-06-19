# Step 5a: D4 Symmetry Canonicalization + Base-3 Packing

Implement the symmetry framework and board encoding that the book builder and runtime agent will consume (plan §4 technique 5, §6).

## What this step produces

1. **D4 permutation tables** — 8 precomputed cell-index permutations (identity, rotate 90/180/270, reflect H/V/D1/D2) for 6×6.
2. **`canonicalize(me, opp)`** — returns `(canon_me, canon_opp, transform_id)` by picking the symmetry that produces the minimum base-3 key.
3. **`inverse_transform(move_cell, transform_id)`** — maps a stored move back through the inverse symmetry.
4. **Base-3 pack/unpack** — collision-free `uint64` encoding of a 6×6 board state.
5. **Verification driver** — tests that all 8 transforms preserve game value, round-trip correctly, and canonicalization is deterministic.

## Frozen contract (do NOT edit)

- `bitboard6.hpp` — bitboard primitives (used to construct test positions)
- `solver.hpp` — solver (used to verify value under symmetry)
- `bindings.cpp`, `solver_backend.py`, `setup.py` — the solver import surface
- `solver_test.cpp`, `differential.py`, `environment.py` — test infrastructure

New work imports these — it does not edit them.

## Deliverable: `symmetry.py`

The entire deliverable is a single file `symmetry.py` with this public surface:

```python
# Constants
SYM_IDENTITY = 0
SYM_ROT90    = 1
SYM_ROT180   = 2
SYM_ROT270   = 3
SYM_REFL_H   = 4   # horizontal mirror (flip left-right)
SYM_REFL_V   = 5   # vertical mirror (flip top-bottom)
SYM_REFL_D1  = 6   # main diagonal mirror
SYM_REFL_D2  = 7   # anti-diagonal mirror
N_SYMS = 8

# Precomputed: perm[transform][cell] = destination cell
# Populated at module load time.
PERM: list[list[int]]   # 8 × 36

def permute_mask(mask: int, transform: int) -> int:
    """Apply a cell permutation to a 36-bit mask."""

def canonicalize(me: int, opp: int) -> tuple[int, int, int]:
    """Return (canon_me, canon_opp, transform) where transform
    is the symmetry (0..7) that gives the minimum base-3 key.
    Tie-breaking: smallest transform index."""

def inverse_transform(cell: int, transform: int) -> int:
    """Map a cell back through the inverse of `transform`.
    The inverse of transform t is:
      sym_ids[t] where sym_ids maps each transform to its inverse."""

def pack_key(me: int, opp: int) -> int:
    """Collision-free uint64 key: sum_{cell} state[cell] * 3^cell.
    state: 0 = empty, 1 = me, 2 = opp.  Side-to-move is implicit."""

def unpack_key(key: int) -> tuple[int, int]:
    """Inverse of pack_key.  Returns (me, opp) bitmasks."""

def apply_symmetry(me: int, opp: int, transform: int) -> tuple[int, int]:
    """Apply a symmetry transform to both masks; return (new_me, new_opp)."""
```

## Implementation notes

### Permutation tables
At module load, build the 8 × 36 permutation table using coordinate transforms. Each cell `(r, c)` maps to:

| # | Transform | (r,c) → |
|---|-----------|---------|
| 0 | identity | `(r, c)` |
| 1 | rotate 90° CW | `(c, 5-r)` |
| 2 | rotate 180° | `(5-r, 5-c)` |
| 3 | rotate 270° CW | `(5-c, r)` |
| 4 | reflect H | `(r, 5-c)` |
| 5 | reflect V | `(5-r, c)` |
| 6 | reflect D1 | `(c, r)` |
| 7 | reflect D2 | `(5-c, 5-r)` |

Cell index = `r * 6 + c`. Permutation just maps `old_idx` → `new_idx` for each of the 36 cells.

Also precompute `SYM_INV` — a length-8 array where `SYM_INV[t]` = the transform that inverts `t`. For example, rotate 90° (1) is inverted by rotate 270° (3).

### `permute_mask`
For each set bit in the mask, move it from bit `i` to bit `PERM[t][i]`. Efficient implementation: iterate set bits with `bit = mask & -mask; idx = (bit.bit_length() - 1); new_mask |= 1 << PERM[t][idx]; mask ^= bit`.

### `canonicalize`
Compute `pack_key(apply_symmetry(me, opp, t))` for `t = 0..7`. Return the masks and transform index for the minimum key. Python's `min` over `(key, t)` tuples works naturally.

### Base-3 packing
Precompute `POW3 = [3**i for i in range(36)]` as Python ints.

```
key = 0
for cell in range(36):
    if (me >> cell) & 1:
        state = 1    # me
    elif (opp >> cell) & 1:
        state = 2    # opp
    else:
        state = 0    # empty
    key += state * POW3[cell]
```

Unpacking: extract state per cell via `(key // POW3[cell]) % 3`, build masks from cells with state 1 or 2.

Since `3**36 ≈ 1.5×10¹⁷ < 2⁶³`, the key fits in a signed 64-bit int (Python handles arbitrary precision; numpy will store as `uint64`).

## Verification

The file should be executable as `python3 symmetry.py` and self-verify. Run:

```bash
python3 symmetry.py  # exit 0, print "ALL SYMMETRY CHECKS PASSED"
```

The verification must check:

1. **Permutation table integrity**: For every transform, applying it then its inverse gives back the original cell index. Every cell 0..35 appears exactly once per transform (bijection).

2. **Value invariance**: For 10 random non-terminal positions (8–20 empties), compute `solve_wld(me, opp)` and `solve_wld(apply_symmetry(me, opp, t))` for each transform `t`. All 8 × 10 = 80 comparisons must return the same sign (win/draw/loss). Use `solver_backend.Solver`.

3. **Canonical form**: `canonicalize(me, opp)` returns the *same* `(canon_me, canon_opp)` for all 8 symmetrical variants of the same board.

4. **Base-3 round-trip**: For 100 random positions, `unpack_key(pack_key(me, opp)) == (me, opp)`.

5. **Determinism**: Two calls to `canonicalize` with the same position return identical results.

## Acceptance criteria

- `python3 symmetry.py` prints `ALL SYMMETRY CHECKS PASSED` and exits 0
- The 8 permutation tables are bijections over 0..35
- Solver value sign is invariant under all 8 transforms
- All 8 symmetric variants of a board canonicalize to the same key
- Base-3 round-trip is lossless for any 36-bit board

## Why this is useful now

- D4 symmetry reduces the book size 4–8× and improves TT hit rate
- `canonicalize` and `pack_key` are the first thing the book builder calls per position
- Independent of the book builder — can be verified today, merged, and frozen
- The same symmetry tables can later be applied to the C++ TT for more hits

## Files to create

- `symmetry.py` — the full module with self-test

## Files to NOT touch

All existing files remain unmodified.
