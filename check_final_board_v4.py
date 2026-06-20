"""Three comparisons for each transform t that produced a legal game:

1. DIRECT: env_final vs pub_final (no transforms at all) — expected to FAIL
   because initial convention differs.
2. INVERSE: t_inv(env_final) vs pub_final — checks if the env game's final
   board, expressed in Feinstein coordinates, matches the published board.
3. FORWARD (the buggy one): env_final vs t(pub_final) — the double-transform
   check that the ORIGINAL script was doing, which trivially passes for any t.

The point is to show *why* the original code was wrong and what each comparison means.
"""

import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')

from environment import OthelloEnv
import numpy as np

N = 6
PASS = N * N

FEINSTEIN_MOVES = [
    "d3","c5","d6","e3","f5","f4","e2","d2",
    "c2","e6","e7","g5","c4","c3","g4","g3",
    "f3","c7","b5","d7","b7","b3","c6","b6",
    "f7","f6","b4","b2","g6","g7","pa","f2","g2",
]

# forward: Feinstein → env   |   inverse: env → Feinstein
FWD = [
    lambda r,c:(r,c),                         # 0 identity
    lambda r,c:(c,N-1-r),                     # 1 rot90
    lambda r,c:(N-1-r,N-1-c),                 # 2 rot180
    lambda r,c:(N-1-c,r),                     # 3 rot270
    lambda r,c:(r,N-1-c),                     # 4 reflect H
    lambda r,c:(N-1-r,c),                     # 5 reflect V
    lambda r,c:(c,r),                         # 6 reflect D1
    lambda r,c:(N-1-c,N-1-r),                 # 7 reflect D2
]
INV = [
    lambda r,c:(r,c),                         # 0 = inv(0)
    lambda r,c:(N-1-c,r),                     # 1 = inv(3) = rot270
    lambda r,c:(N-1-r,N-1-c),                 # 2 = inv(2) = rot180
    lambda r,c:(c,N-1-r),                     # 3 = inv(1) = rot90
    lambda r,c:(r,N-1-c),                     # 4 = inv(4) = reflect H
    lambda r,c:(N-1-r,c),                     # 5 = inv(5) = reflect V
    lambda r,c:(c,r),                         # 6 = inv(6) = reflect D1
    lambda r,c:(N-1-c,N-1-r),                 # 7 = inv(7) = reflect D2
]
NAMES = ["id","R90","R180","R270","H","V","D1","D2"]

DIAGRAM = [
    "() () () () () ##",
    "() () ## () ## ()",
    "## ## () ## () ()",
    "## ## ## () () ()",
    "() () ## ## () ()",
    "## ## ## ## ## ()",
]

def parse(lines):
    b = np.zeros((N,N), dtype=np.int8)
    for r,l in enumerate(lines):
        for c,tok in enumerate(l.strip().split()):
            b[r,c] = 1 if tok=="##" else -1
    return b

pub = parse(DIAGRAM)

def fein_to_action(token):
    if token=="pa": return PASS
    return (int(token[1:])-2) * N + (ord(token[0])-ord('a')-1)

for t in [1,3,4,5]:
    env = OthelloEnv(board_size=N)
    obs = env.reset()
    for tok in FEINSTEIN_MOVES:
        a = fein_to_action(tok)
        if tok=="pa":
            mapped = PASS
        else:
            fr, fc = a // N, a % N
            er, ec = FWD[t](fr, fc)
            mapped = er * N + ec
        obs, _, done, _ = env.step(mapped)
    env_final = env.board_abs

    # --- 1. Direct ---
    direct_mm = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != pub[r,c])

    # --- 2. Inverse ---
    inv_env = np.zeros((N,N), dtype=np.int8)
    for rf in range(N):
        for cf in range(N):
            re, ce = INV[t](rf, cf)
            inv_env[rf, cf] = env_final[re, ce]
    inv_mm = sum(1 for r in range(N) for c in range(N) if inv_env[r,c] != pub[r,c])

    # --- 3. Forward (the buggy version) ---
    fwd_pub = np.zeros((N,N), dtype=np.int8)
    for rf in range(N):
        for cf in range(N):
            re, ce = FWD[t](rf, cf)
            fwd_pub[re, ce] = pub[rf, cf]
    fwd_mm = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != fwd_pub[r,c])

    print(f"t={t} ({NAMES[t]}):")
    print(f"  1. DIRECT  (env_final vs pub)              : {direct_mm}/36 mismatch")
    print(f"  2. INVERSE (t_inv(env_final) vs pub)       : {inv_mm}/36 mismatch")
    print(f"  3. FORWARD (env_final vs t(pub))           : {fwd_mm}/36 mismatch")
    print()
    if inv_mm == 0:
        print("  ** INVERSE MATCHES — transform correctly maps coordinate frame")
        print("  t_inv(env_final) = published board:")
        for r in range(N):
            row = " ".join("B" if inv_env[r,c]==1 else "W" for c in range(N))
            print(f"    {row}")
        print()
