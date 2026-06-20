"""Diagnose coordinate mapping: does the parsed Feinstein initial land on
the true center {2,3} x {2,3} of the 6x6 board?

The move parser in gen_feinstein_corpus.py uses:
  col = ord(letter) - ord('a') - 1    # B→0, D→2, E→3, G→5
  row = int(row_str) - 2              # 2→0, 4→2, 5→3, 7→5

The diagram parser should use the *same* mapping.
"""
import numpy as np

N = 6

# ---- Explicit column index table ----
print("=== COLUMN MAPPING ===")
for letter in "ABCDEFGH":
    col6 = ord(letter) - ord('a') - 1  # same as gen_feinstein_corpus.py
    print(f"  8x8 col {letter} → 6x6 col {col6:2d}  {'(inner)' if col6 >= 0 and col6 < 6 else '(outer)'}")

print("\n=== ROW MAPPING ===")
for rownum in range(1, 9):
    row6 = rownum - 2  # same as gen_feinstein_corpus.py
    print(f"  8x8 row {rownum} → 6x6 row {row6:2d}  {'(inner)' if row6 >= 0 and row6 < 6 else '(outer)'}")

# ---- Now parse the published initial diagram ----
# From the page:
#   A  B  C  D  E  F  G  H
# 4 |  |  |  |()|##|  |  |  |
# 5 |  |  |  |##|()|  |  |  |
#
# Inner board (cols B-G, rows 2-7):
# Row 4 (6x6 row 2): B4=., C4=., D4=(), E4=##, F4=., G4=.
# Row 5 (6x6 row 3): B5=., C5=., D5=##, E5=(), F5=., G5=.

fein_init = np.zeros((N, N), dtype=np.int8)

# D4 = col D(→2), row 4(→2) = ()
fein_init[2, 2] = -1  # White, at 6x6 (row=2, col=2)
# E4 = col E(→3), row 4(→2) = ##
fein_init[2, 3] =  1  # Black, at 6x6 (row=2, col=3)
# D5 = col D(→2), row 5(→3) = ##
fein_init[3, 2] =  1  # Black, at 6x6 (row=3, col=2)
# E5 = col E(→3), row 5(→3) = ()
fein_init[3, 3] = -1  # White, at 6x6 (row=3, col=3)

print("\n=== PARSED FEINSTEIN INITIAL (corrected) ===")
print("  Occupied cells:")
for r in range(N):
    for c in range(N):
        if fein_init[r,c] != 0:
            color = "B" if fein_init[r,c]==1 else "W"
            print(f"    6x6 (row={r}, col={c}) = {color}")

print("\n  6x6 board:")
for r in range(N):
    row = " ".join("B" if fein_init[r,c]==1 else ("W" if fein_init[r,c]==-1 else ".") for c in range(N))
    four_spaces = "    "
    print(f"{four_spaces}{row}")

center_cols = sorted(set(c for r in range(N) for c in range(N) if fein_init[r,c] != 0 and fein_init[r,c] == abs(fein_init[r,c])))
occupied = [(r,c) for r in range(N) for c in range(N) if fein_init[r,c] != 0]
print(f"\n  Occupied cells (row, col): {occupied}")
print(f"  True center: rows {{2,3}} x cols {{2,3}}")
print(f"  Occupied rows: {{{','.join(str(r) for r,_ in occupied)}}}")
print(f"  Occupied cols: {{{','.join(str(c) for _,c in occupied)}}}")
on_center = all(r in {2,3} and c in {2,3} for r,c in occupied)
print(f"  AT TRUE CENTER? {on_center}")

# Compare with env initial
import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')
from environment import OthelloEnv
env = OthelloEnv(board_size=N)
obs = env.reset()
env_init = env.board_abs

print("\n=== ENV INITIAL ===")
env_occupied = [(r,c) for r in range(N) for c in range(N) if env_init[r,c] != 0]
print(f"  Occupied cells (row, col, color):")
for r,c in env_occupied:
    color = "B" if env_init[r,c]==1 else "W"
    print(f"    6x6 (row={r}, col={c}) = {color}")
print(f"  Occupied rows: {{{','.join(str(r) for r,_ in env_occupied)}}}")
print(f"  Occupied cols: {{{','.join(str(c) for _,c in env_occupied)}}}")
on_center = all(r in {2,3} and c in {2,3} for r,c in env_occupied)
print(f"  AT TRUE CENTER? {on_center}")
