"""Verify: for each transform t that maps feinstein_init -> env_init,
does env_final == t(pub)? This is the non-circular test because:

  - t was derived from FIXED initial grids (no moves involved)
  - pub is the FIXED published final board (no transforms)
  - env_final comes from replaying the MOVES through env

If env_final == t(pub), the transform is correct: the env game
matches the published game under the D4 mapping.

The script checks ALL FOUR comparisons explicitly:
  1. direct: env_final == pub
  2. t_inv_of_env: env_final[inv_t(r,c)] == pub[r,c]  (i.e., t(env_final) == pub)
  3. t_of_pub:   env_final[r,c] == pub[inv_t(r,c)]    (i.e., env_final == t(pub))
  4. Show a few sample cells for manual verification.
"""
import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')
from environment import OthelloEnv
import numpy as np

N = 6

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
INV = [
    lambda r,c:(r,c),                         # inv of 0
    lambda r,c:(N-1-c,r),                     # inv of 1 = 3
    lambda r,c:(N-1-r,N-1-c),                 # inv of 2
    lambda r,c:(c,N-1-r),                     # inv of 3 = 1
    lambda r,c:(r,N-1-c),                     # inv of 4
    lambda r,c:(N-1-r,c),                     # inv of 5
    lambda r,c:(c,r),                         # inv of 6
    lambda r,c:(N-1-c,N-1-r),                 # inv of 7
]
NAMES = ["id","R90","R180","R270","H","V","D1","D2"]

# Published final board
DIAGRAM = ["W W W W W B","W W B W B W","B B W B W W","B B B W W W","W W B B W W","B B B B B W"]
pub = np.zeros((N,N), dtype=np.int8)
for r,line in enumerate(DIAGRAM):
    for c,tok in enumerate(line.strip().split()):
        pub[r,c] = 1 if tok=="B" else -1

FEINSTEIN_MOVES = [
    "d3","c5","d6","e3","f5","f4","e2","d2",
    "c2","e6","e7","g5","c4","c3","g4","g3",
    "f3","c7","b5","d7","b7","b3","c6","b6",
    "f7","f6","b4","b2","g6","g7","pa","f2","g2",
]

print("=== FORWARD check: does env_final == t(pub)? ===")
print("(t was derived from fixed initial grids, NOT from replay)\n")

for t in [1,3,4,5]:
    env = OthelloEnv(board_size=N)
    obs = env.reset()
    for tok in FEINSTEIN_MOVES:
        if tok == "pa":
            a = N*N
        else:
            c6 = ord(tok[0]) - ord('a') - 1
            r6 = int(tok[1:]) - 2
            rr, cc = FWD[t](r6, c6)
            a = rr * N + cc
        obs, _, done, _ = env.step(a)
    env_final = env.board_abs

    # --- 1. Direct ---
    direct_mm = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != pub[r,c])

    # --- 2. t_of_pub: env_final[r,c] == pub[INV[t](r,c)] ---
    t_of_pub = np.zeros((N,N), dtype=np.int8)
    for r in range(N):
        for c in range(N):
            ri, ci = INV[t](r, c)
            t_of_pub[r,c] = pub[ri, ci]
    fwd_mm = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != t_of_pub[r,c])

    # --- 3. t_of_env: env_final[INV[t](r,c)] == pub[r,c] ---
    t_of_env = np.zeros((N,N), dtype=np.int8)
    for r in range(N):
        for c in range(N):
            ri, ci = INV[t](r, c)
            t_of_env[r,c] = env_final[ri, ci]
    inv_mm = sum(1 for r in range(N) for c in range(N) if t_of_env[r,c] != pub[r,c])

    print(f"t={t} ({NAMES[t]}): direct={direct_mm}  env==t(pub)={fwd_mm}  t(env)==pub={inv_mm}")

    if fwd_mm == 0:
        print(f"  CONFIRMED: env_final == t({NAMES[t]})(pub)")
    if inv_mm == 0:
        print(f"  CONFIRMED: t({NAMES[t]})(env_final) == pub")

    # Show a few sample cells to verify manually
    print(f"  Sample cells (r,c): env_final | t(pub) | pub[inv_t(r,c)]")
    for rc in [(0,0), (0,1), (0,5), (5,0), (5,5), (2,2), (2,3)]:
        r, c = rc
        ef = env_final[r,c]
        tp = t_of_pub[r,c]
        ri, ci = INV[t](r, c)
        pub_val = pub[ri, ci]
        ef_str = "B" if ef==1 else "W"
        tp_str = "B" if tp==1 else "W"
        pb_str = "B" if pub_val==1 else "W"
        print(f"    ({r},{c}): env={ef_str}  t(pub)={tp_str}  pub({ri},{ci})={pb_str}  {'OK' if ef==tp else 'MISMATCH'}")
    print()
