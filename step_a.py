"""Step A: test no-transform hypothesis.
Print env initial board, check if d3 is legal with NO D4 transform.
"""
import sys
sys.path.insert(0, '/home/cube/projects/OthelloCpp')
from environment import OthelloEnv
import numpy as np

N = 6

env = OthelloEnv(board_size=N)
obs = env.reset()
env_init = env.board_abs

print("=== Env initial board (untouched, no transform) ===")
for r in range(N):
    row = " ".join("B" if env_init[r,c]==1 else ("W" if env_init[r,c]==-1 else ".") for c in range(N))
    print(f"  {row}")

# d3 -> 6x6 via standard mapping (B->0, C->1, ..., row 2->0, etc.)
# d3: letter=d(3), col=3-1=2; row=3-2=1; action=1*6+2=8
letter = 'd'
col6 = ord(letter) - ord('a') - 1  # 2
row6 = 3 - 2                        # 1
action8 = row6 * N + col6           # 8

print(f"\nd3 -> 6x6 (row={row6}, col={col6}) -> action={action8}")

print(f"\nLegal actions at env init: {sorted(obs['legal_actions'])}")
legal = action8 in obs['legal_actions']
print(f"action {action8} legal? {legal}")

if legal:
    # Continue: replay all 33 plies untransformed, compare final board
    FEINSTEIN_MOVES = [
        "d3","c5","d6","e3","f5","f4","e2","d2",
        "c2","e6","e7","g5","c4","c3","g4","g3",
        "f3","c7","b5","d7","b7","b3","c6","b6",
        "f7","f6","b4","b2","g6","g7","pa","f2","g2",
    ]
    app = env.action  # python 0-arg .action? No, env doesn't have .action
    # Just replay
    obs = env.reset()
    for ply, token in enumerate(FEINSTEIN_MOVES, start=1):
        if token == "pa":
            a = N*N
        else:
            c6 = ord(token[0]) - ord('a') - 1
            r6 = int(token[1:]) - 2
            a = r6 * N + c6
        legal = obs['legal_actions']
        if a not in legal:
            print(f"  PLY {ply} ({token}): action {a} ILLEGAL — game stops")
            break
        obs, _, done, _ = env.step(a)
    else:
        # All 33 plies played
        env_final = env.board_abs
        print(f"\n--- All 33 plies played with NO transform ---")
        print(f"Final disc counts: B={int(np.sum(env_final==1))}, W={int(np.sum(env_final==-1))}")
        print(f"Env final board:")
        for r in range(N):
            row = " ".join("B" if env_final[r,c]==1 else "W" for c in range(N))
            print(f"  {row}")

        # Published final board
        DIAGRAM = ["W W W W W B","W W B W B W","B B W B W W","B B B W W W","W W B B W W","B B B B B W"]
        pub = np.zeros((N,N), dtype=np.int8)
        for r,line in enumerate(DIAGRAM):
            for c,tok in enumerate(line.strip().split()):
                pub[r,c] = 1 if tok=="B" else -1

        mismatches = sum(1 for r in range(N) for c in range(N) if env_final[r,c] != pub[r,c])
        if mismatches == 0:
            print(f"\n** 36/36 MATCH with published board — no transform needed! **")
        else:
            print(f"\n{mismatches}/36 mismatches vs published board")
else:
    print("-> Step A FAILS: d3 is illegal untransformed. Must proceed to Step B.")
