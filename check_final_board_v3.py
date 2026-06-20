"""Compare env's final board DIRECTLY (no transforms on the comparison
itself) against the fixed published final board from Feinstein's page.

This script is intentionally explicit about every comparison step.
"""

import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')

from environment import OthelloEnv
import numpy as np

N = 6
CELLS = N * N
PASS = CELLS

FEINSTEIN_MOVES = [
    "d3", "c5", "d6", "e3", "f5", "f4", "e2", "d2",
    "c2", "e6", "e7", "g5", "c4", "c3", "g4", "g3",
    "f3", "c7", "b5", "d7", "b7", "b3", "c6", "b6",
    "f7", "f6", "b4", "b2", "g6", "g7", "pa", "f2",
    "g2",
]

# --- D4 transforms: map Feinstein 6x6 (row, col) → env 6x6 (row, col) ---
TRANSFORMS = [
    lambda r, c: (r, c),                            # 0: identity
    lambda r, c: (c, N - 1 - r),                    # 1: rotate 90 CW
    lambda r, c: (N - 1 - r, N - 1 - c),            # 2: rotate 180
    lambda r, c: (N - 1 - c, r),                    # 3: rotate 270 CW
    lambda r, c: (r, N - 1 - c),                    # 4: reflect H
    lambda r, c: (N - 1 - r, c),                    # 5: reflect V
    lambda r, c: (c, r),                            # 6: reflect D1
    lambda r, c: (N - 1 - c, N - 1 - r),            # 7: reflect D2
]

TRANSFORM_NAMES = [
    "identity", "rot90 CW", "rot180", "rot270 CW",
    "reflect H", "reflect V", "reflect D1", "reflect D2",
]

# --- Fixed published final board (Feinstein 6x6 coords, never transformed) ---
# From the page bottom grid: ##=B=+1, ()=W=-1
# Row order = Feinstein rows 2..7 (B..G, 2..7)
DIAGRAM_LINES = [
    "() () () () () ##",
    "() () ## () ## ()",
    "## ## () ## () ()",
    "## ## ## () () ()",
    "() () ## ## () ()",
    "## ## ## ## ## ()",
]

def parse_diagram(lines):
    board = np.zeros((N, N), dtype=np.int8)
    for r, line in enumerate(lines):
        for c, tok in enumerate(line.strip().split()):
            board[r, c] = 1 if tok == "##" else -1
    return board

pub_final = parse_diagram(DIAGRAM_LINES)

def feinstein_to_move(token):
    """Convert 'd3' → (r_6x6, c_6x6) or 'pa' → PASS."""
    if token == "pa":
        return PASS
    col6 = ord(token[0]) - ord('a') - 1
    row6 = int(token[1:]) - 2
    return row6, col6

# --- Check the env initial position ---
env = OthelloEnv(board_size=N)
obs = env.reset()
env_init = env.board_abs.copy()
print("=== ENV INITIAL POSITION (Convention: unknowns) ===")
for r in range(N):
    row = " ".join("B" if env_init[r,c]==1 else ("W" if env_init[r,c]==-1 else ".") for c in range(N))
    print(f"  {row}")
print()

# --- Determine Feinstein initial from the same page diagram ---
# D4=(), E4=##, D5=##, E5=()
fein_init = np.zeros((N,N), dtype=np.int8)
fein_init[2, 3] = -1  # D4 = White
fein_init[2, 4] =  1  # E4 = Black
fein_init[3, 3] =  1  # D5 = Black
fein_init[3, 4] = -1  # E5 = White

print("=== FEINSTEIN INITIAL POSITION (Convention A from page) ===")
for r in range(N):
    row = " ".join("B" if fein_init[r,c]==1 else ("W" if fein_init[r,c]==-1 else ".") for c in range(N))
    print(f"  {row}")
print()

# Check: does any D4 transform map fein_init to env_init?
print("=== D4 TRANSFORM MAPPING CHECK (fein_init → env_init) ===")
mapping_found = False
for t in range(8):
    t_init = np.zeros((N,N), dtype=np.int8)
    for r in range(N):
        for c in range(N):
            if fein_init[r,c] != 0:
                r2, c2 = TRANSFORMS[t](r, c)
                t_init[r2, c2] = fein_init[r,c]
    if np.array_equal(t_init, env_init):
        mapping_found = True
        print(f"  t={t} ({TRANSFORM_NAMES[t]}): MATCHES")
if not mapping_found:
    print("  NONE of the 8 D4 transforms maps Feinstein initial → env initial")
print()

# --- Now: play the game for each transform, compare final board against pub_final ---
print("=== FINAL BOARD COMPARISON (env_final vs fixed pub_final, DIRECT) ===")
print()
for t in range(8):
    env = OthelloEnv(board_size=N)
    obs = env.reset()
    game_ok = True
    for ply, token in enumerate(FEINSTEIN_MOVES, start=1):
        if token == "pa":
            mapped = PASS
        else:
            fein_r, fein_c = feinstein_to_move(token)
            env_r, env_c = TRANSFORMS[t](fein_r, fein_c)
            mapped = env_r * N + env_c
        legal = obs["legal_actions"]
        if mapped not in legal:
            game_ok = False
            break
        obs, _, done, _ = env.step(mapped)
    if not game_ok:
        continue  # only test transforms that produced a legal game

    env_final = env.board_abs  # +1=Black, -1=White, in env coords

    # DIRECT comparison: env_final[r, c] vs pub_final[r, c]
    mismatches = 0
    details = []
    for r in range(N):
        for c in range(N):
            if env_final[r, c] != pub_final[r, c]:
                mismatches += 1
                details.append((r, c, env_final[r,c], pub_final[r,c]))

    print(f"t={t} ({TRANSFORM_NAMES[t]}): {mismatches} / 36 cells mismatch")
    if mismatches <= 5 and mismatches > 0:
        for r, c, ev, pv in details:
            print(f"    env({r},{c})={'B' if ev==1 else 'W'} vs pub({r},{c})={'B' if pv==1 else 'W'}")
    if mismatches == 0:
        print(f"  ** PERFECT MATCH **")
        print(f"  env final board:")
        for r in range(N):
            row = " ".join("B" if env_final[r,c]==1 else "W" for c in range(N))
            print(f"    {row}")
    print()
