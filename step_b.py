"""Step B: Find transform t from fixed initial grids only.

1. Print both fixed initial boards side by side.
2. Search all 8 D4 transforms for t(feinstein_initial) == env_initial.
   - No moves, no replay — just two grids and a transform check.
3. Check: is env_initial self-symmetric under any non-identity D4?
   If yes, multiple t could legitimately map one grid to the other.
4. Report EXACTLY which t values map feinstein_init to env_init,
   cell by cell, and explain any multiplicity.
"""
import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')
from environment import OthelloEnv
import numpy as np

N = 6

# --- Env initial (from OthelloEnv.reset(), fixed, never transformed) ---
env = OthelloEnv(board_size=N)
obs = env.reset()
env_init = env.board_abs.copy()

# --- Feinstein initial (from published diagram, fixed, never transformed) ---
# Diagram at https://www.maths.nottingham.ac.uk/plp/pmzjff/Othello/6x6sol.html:
#   A  B  C  D  E  F  G  H
# 4 |  |  |  |()|##|  |  |  |
# 5 |  |  |  |##|()|  |  |  |
#
# Inner 6x6 (cols B-G, rows 2-7):
# Row 4 (6x6 row 2): D4=()=White, E4=##=Black
# Row 5 (6x6 row 3): D5=##=Black, E5=()=White
#
# Column mapping: 8x8 col letter -> 6x6 col = ord(letter)-ord('a')-1
#   B->0, C->1, D->2, E->3, F->4, G->5
# Row mapping: fein_row -> 6x6 row = fein_row - 2
#   2->0, 3->1, 4->2, 5->3, 6->4, 7->5

fein_init = np.zeros((N, N), dtype=np.int8)
# D4 = col D(->2), row 4(->2) = ()
fein_init[2, 2] = -1  # White
# E4 = col E(->3), row 4(->2) = ##
fein_init[2, 3] =  1  # Black
# D5 = col D(->2), row 5(->3) = ##
fein_init[3, 2] =  1  # Black
# E5 = col E(->3), row 5(->3) = ()
fein_init[3, 3] = -1  # White

# --- D4 transforms (Feinstein coords -> env coords) ---
FWD = [
    lambda r,c:(r,c),                         # 0 identity
    lambda r,c:(c,N-1-r),                     # 1 rot90 CW
    lambda r,c:(N-1-r,N-1-c),                 # 2 rot180
    lambda r,c:(N-1-c,r),                     # 3 rot270 CW
    lambda r,c:(r,N-1-c),                     # 4 reflect H
    lambda r,c:(N-1-r,c),                     # 5 reflect V
    lambda r,c:(c,r),                         # 6 reflect D1
    lambda r,c:(N-1-c,N-1-r),                 # 7 reflect D2
]
NAMES = ["id","R90","R180","R270","H","V","D1","D2"]

def apply_transform_to_board(t, src):
    """Return dst such that dst[t(r,c)] = src[r,c]."""
    dst = np.zeros((N,N), dtype=np.int8)
    for r in range(N):
        for c in range(N):
            if src[r,c] != 0:
                r2, c2 = FWD[t](r, c)
                if dst[r2,c2] != 0:
                    return None  # collision! two pieces mapped to same cell
                dst[r2,c2] = src[r,c]
    return dst

def board_eq(a, b):
    for r in range(N):
        for c in range(N):
            if a[r,c] != b[r,c]:
                return False
    return True

def occupied(arr):
    return [(r,c,int(arr[r,c])) for r in range(N) for c in range(N) if arr[r,c] != 0]

# --- 1. Print both boards side by side ---
print("=== FIXED INITIAL BOARDS (no transforms applied) ===")
print()
print("  Env initial                    Feinstein initial")
print("  (from OthelloEnv.reset())      (from published diagram)")
for r in range(N):
    erow = " ".join("B" if env_init[r,c]==1 else ("W" if env_init[r,c]==-1 else ".") for c in range(N))
    frow = " ".join("B" if fein_init[r,c]==1 else ("W" if fein_init[r,c]==-1 else ".") for c in range(N))
    print(f"  {erow}           {frow}")

print(f"\n  Occupied cells:")
for r,c,v in occupied(env_init):
    print(f"    env ({r},{c})={'B' if v==1 else 'W'}")
for r,c,v in occupied(fein_init):
    print(f"    fein ({r},{c})={'B' if v==1 else 'W'}")

# --- 2. Find t such that t(fein_init) == env_init ---
print("\n=== SEARCH: which t maps feinstein_init -> env_init? ===")
matches = []
for t in range(8):
    result = apply_transform_to_board(t, fein_init)
    if result is None:
        print(f"  t={t} ({NAMES[t]}): COLLISION (two fein cells map to same env cell)")
        continue
    eq = board_eq(result, env_init)
    if eq:
        matches.append(t)
        print(f"  t={t} ({NAMES[t]}): MATCH")
    else:
        # Show which occupied cells differ
        diffs = []
        for r in range(N):
            for c in range(N):
                if fein_init[r,c] != 0:
                    rr, cc = FWD[t](r, c)
                    if env_init[rr,cc] != fein_init[r,c]:
                        diffs.append((r,c,rr,cc,fein_init[r,c],env_init[rr,cc]))
        mismatch_str = "; ".join(f"fein({r},{c})={'B' if fv==1 else 'W'}->env({rr},{cc})={'B' if ev==1 else 'W'}" for r,c,rr,cc,fv,ev in diffs[:4])
        print(f"  t={t} ({NAMES[t]}): NO (mismatches: {mismatch_str})")

if not matches:
    print("\n*** NO transform maps feinstein_init -> env_init ***")
    print("*** This means the two initial positions are not D4-related. ***")
    sys.exit(1)

# --- 3. Check env_initial self-symmetry ---
print("\n=== ENV INITIAL SELF-SYMMETRY CHECK ===")
self_syms = []
for t in [0,1,2,3,4,5,6,7]:
    if t == 0:
        self_syms.append(0)
        continue
    result = apply_transform_to_board(t, env_init)
    if result is not None and board_eq(result, env_init):
        self_syms.append(t)
print(f"  Non-identity self-symmetries of env_init: {[NAMES[t] for t in self_syms if t != 0]}")
print(f"  This means {len(self_syms)} transform(s) can map feinstein->env")

# --- 4. Report EXACTLY the working transforms ---
print("\n=== FINAL ANSWER ===")
print(f"  Transforms that map feinstein_init -> env_init: {[NAMES[t] for t in matches]}")
print()
if len(matches) == 1:
    print(f"  Unique correct transform: t={matches[0]} ({NAMES[matches[0]]})")
elif len(matches) > 1:
    print(f"  Multiple transforms work because env_init has {len([t for t in self_syms if t!=0])} non-identity self-symmetries.")
    print(f"  All {len(matches)} transforms produce the same game up to D4 symmetry.")
    print(f"  Picking the first found: t={matches[0]} ({NAMES[matches[0]]})")

# --- 5. Validate with full replay (derived independently, now confirm) ---
FEINSTEIN_MOVES = [
    "d3","c5","d6","e3","f5","f4","e2","d2",
    "c2","e6","e7","g5","c4","c3","g4","g3",
    "f3","c7","b5","d7","b7","b3","c6","b6",
    "f7","f6","b4","b2","g6","g7","pa","f2","g2",
]

for t in matches:
    env2 = OthelloEnv(board_size=N)
    obs = env2.reset()
    game_ok = True
    for tok in FEINSTEIN_MOVES:
        if tok == "pa":
            a = N*N
        else:
            c6 = ord(tok[0]) - ord('a') - 1
            r6 = int(tok[1:]) - 2
            rr, cc = FWD[t](r6, c6)
            a = rr * N + cc
        if a not in obs['legal_actions']:
            game_ok = False
            break
        obs, _, done, _ = env2.step(a)
    if not game_ok:
        print(f"\n  t={t} ({NAMES[t]}): REPLAY FAILED (illegal move)")
        continue

    env_final = env2.board_abs

    # Published final board (fixed reference)
    DIAGRAM = ["W W W W W B","W W B W B W","B B W B W W","B B B W W W","W W B B W W","B B B B B W"]
    pub = np.zeros((N,N), dtype=np.int8)
    for r,line in enumerate(DIAGRAM):
        for c,tok in enumerate(line.strip().split()):
            pub[r,c] = 1 if tok=="B" else -1

    mismatches = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != pub[r,c])
    print(f"\n  t={t} ({NAMES[t]}): REPLAY OK, final board vs pub: {mismatches}/36 mismatch")

    if mismatches > 0:
        # Maybe check t_inv(env_final) == pub?
        inv_t = {0:0, 1:3, 2:2, 3:1, 4:4, 5:5, 6:6, 7:7}[t]
        inv_env = np.zeros((N,N), dtype=np.int8)
        for rf in range(N):
            for cf in range(N):
                re, ce = FWD[inv_t](rf, cf)
                inv_env[rf, cf] = env_final[re, ce]
        inv_mm = sum(1 for r in range(N) for c in range(N) if inv_env[r,c] != pub[r,c])
        print(f"    t_inv(env_final) vs pub: {inv_mm}/36 mismatch")
    else:
        print(f"    ** 36/36 MATCH — confirmation! **")
        print(f"    Env final board:")
        for r in range(N):
            row = " ".join("B" if env_final[r,c]==1 else "W" for c in range(N))
            print(f"      {row}")
