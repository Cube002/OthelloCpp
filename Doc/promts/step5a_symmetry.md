# Step 5a: D4 Symmetry Canonicalization + Base-3 Packing (IMPLEMENTED)

**Status: IMPLEMENTED** — C++ header (symmetry.hpp) + test driver (symmetry_test.cpp) +
pybind11 bindings (bindings.cpp) + Python fallback (symmetry.py).

The symmetry framework and board encoding that the book builder and runtime
agent consume (plan §4 technique 5, §6).

## What this step produces (as implemented)

1. **D4 permutation tables** — 8 precomputed cell-index permutations (identity,
   rotate 90/180/270, reflect H/V/D1/D2) for 6×6, computed at **compile time**
   (`constexpr`) in C++.
2. **`canonicalize(me, opp)`** — returns `(canon_me, canon_opp, transform_id)`
   by picking the symmetry that produces the minimum base-3 key.
3. **`inverse_transform(move_cell, transform_id)`** — maps a stored move back
   through the inverse symmetry.
4. **Base-3 pack/unpack** — collision-free `uint64` encoding of a 6×6 board state.
5. **Verification driver** — C++ (`symmetry_test.cpp`) and Python
   (`symmetry.py`) tests that all 8 transforms preserve game value, round-trip
   correctly, and canonicalization is deterministic.

## Frozen contract (do NOT edit)

- `bitboard6.hpp` — bitboard primitives (used to construct test positions)
- `solver.hpp` — solver (used to verify value under symmetry)
- `symmetry.hpp` — the C++ symmetry header (compiled, frozen)
- `symmetry_test.cpp` — C++ self-verification driver (frozen)
- `bindings.cpp`, `solver_backend.py`, `setup.py` — the solver import surface
- `solver_test.cpp`, `differential.py`, `environment.py` — test infrastructure

New work imports these — it does not edit them.

## Deliverable: C++ header `symmetry.hpp` (+ pybind11 + Python fallback)

The primary deliverable is the header-only C++ file `symmetry.hpp` with this
public surface. The same API is also exposed via pybind11 (in `othello_cpp`
module) and as a Python fallback in `symmetry.py`.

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

## Implementation (as built)

### C++ header `symmetry.hpp`
The entire symmetry core is a **constexpr header** (`symmetry.hpp`). All tables
are computed at compile time. The key design:

- The 8 × 36 permutation table uses a `constexpr` helper `perm_cell(t, idx)`
  that maps a source cell index through transform `t` using the coordinate
  transforms below. The full table is assembled by `build_perm()` and stored as
  a `constexpr std::array`.
- `SYM_INV` is computed by `build_inv()`: for each transform `t`, it finds the
  unique `cand` such that composing `PERM[t]` with `PERM[cand]` yields the
  identity permutation.
- `POW3` is a `constexpr std::array<uint64_t, 36>` built by `build_pow3()`.
  Since `3³⁶ ≈ 1.5×10¹⁷ < 2⁶³`, all powers and any base-3 key fit in a
  `uint64_t`.

### Permutation tables
Each cell `(r, c)` maps to:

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

Cell index = `r * 6 + c`.

### `permute_mask`
Uses `bb6::ctz64` to iterate set bits: `idx = ctz64(m); out |= 1 << PERM[t][idx]; m &= m - 1`.

### `canonicalize`
Computes `pack_key(apply_symmetry(me, opp, t))` for `t = 0..7`; keeps the
minimum key (strict `<`, so first transform wins ties). Returns
`(canon_me, canon_opp, transform_id)`.

### Base-3 packing
Linear loop over 36 cells, same algorithm as the Python reference. 36
iterations with a lookup into `POW3[cell]` — trivially fast.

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

## Files created / modified

- `symmetry.hpp` — C++ header-only constexpr symmetry tables + public API
- `symmetry_test.cpp` — C++ self-verification driver
- `symmetry.py` — Python reference / fallback (self-contained verification)
- `bindings.cpp` — extended with pybind11 symmetry bindings
- `solver_backend.py` — extended with symmetry import surface

## Files to NOT touch (frozen)

All other existing files remain unmodified.
