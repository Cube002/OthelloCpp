#!/usr/bin/env python3
"""
Differential-test harness for the C++ 6x6 bitboard core.

The oracle is the ARRAY-BASED OthelloEnv (environment.py). It shares no
representation with the bitboard code under test, so a wrong shift / edge guard
/ flip in C++ cannot be hidden by a matching bug in the oracle.

Two subcommands:

  python3 differential.py gen     --out positions.txt [--playouts 2000]
                                  [--random 3000] [--seed 0]
      Build a corpus of (me, opp) positions in the MOVER's frame, one per line
      as "id me opp" (decimal uint64). Sources:
        * random self-play playouts  (realistic reachable positions, incl.
          passes and terminals)
        * random arbitrary boards    (each cell -> empty/me/opp at random;
          dense edge/corner configs that stress every direction's edge guard)
        * a few crafted edge cases   (initial, forced pass, full board)
      Positions are deduplicated.

  python3 differential.py oracle  --in positions.txt > py_answers.txt
      For each position, emit answer lines byte-identical in format to the C++
      `--diff` output, computed with OthelloEnv's array logic:
        <id> MOVES <a0 a1 ...>|PASS
        <id> TERMINAL <0|1>
        <id> COUNT <count(me)> <count(opp)>
        <id> APPLY <action> <me'> <opp'>     (placing moves, ascending)

Then:  diff py_answers.txt cpp_answers.txt    (empty == pass)
"""
import argparse
import random
import sys

import numpy as np
from environment import OthelloEnv

N = 6
CELLS = N * N
PASS = CELLS


# ---------------------------------------------------------------------------
# mask <-> board conversions (mover's frame: +1 = me, -1 = opp, 0 = empty)
# ---------------------------------------------------------------------------
def board_to_masks(board_abs, mover):
    """board_abs (absolute) + which player is the mover -> (me, opp) masks."""
    me = opp = 0
    for r in range(N):
        for c in range(N):
            v = int(board_abs[r, c])
            if v == 0:
                continue
            bit = 1 << (r * N + c)
            if v == mover:
                me |= bit
            else:
                opp |= bit
    return me, opp


def masks_to_board(me, opp):
    """(me, opp) in mover's frame -> board_abs with mover encoded as +1."""
    b = np.zeros((N, N), dtype=np.int8)
    for idx in range(CELLS):
        bit = 1 << idx
        r, c = divmod(idx, N)
        if me & bit:
            b[r, c] = 1
        elif opp & bit:
            b[r, c] = -1
    return b


# ---------------------------------------------------------------------------
# oracle answers (uses OthelloEnv array methods only)
# ---------------------------------------------------------------------------
def oracle_answers(env, me, opp, pid, out):
    board = masks_to_board(me, opp)

    # MOVES — replicate env.get_legal_actions semantics (mover encoded as +1)
    env.board_abs = board.copy()
    env.current_player = 1
    env.done = False
    legal = env.get_legal_actions(1)
    placing = sorted(a for a in legal if a != PASS)
    if not placing:
        out.write(f"{pid} MOVES PASS\n")
    else:
        out.write(f"{pid} MOVES " + " ".join(str(a) for a in placing) + "\n")

    # TERMINAL — neither side has a placing move
    term = 1 if (not env.has_any_normal_move(1)
                 and not env.has_any_normal_move(-1)) else 0
    out.write(f"{pid} TERMINAL {term}\n")

    # COUNT
    cnt_me = int(np.sum(board == 1))
    cnt_opp = int(np.sum(board == -1))
    out.write(f"{pid} COUNT {cnt_me} {cnt_opp}\n")

    # APPLY — flips via env.apply_move on a fresh copy, mover encoded as +1
    for a in placing:
        r, c = divmod(a, N)
        env.board_abs = board.copy()
        env.current_player = 1
        env.apply_move(r, c, 1)
        me2, opp2 = board_to_masks(env.board_abs, 1)
        out.write(f"{pid} APPLY {a} {me2} {opp2}\n")


# ---------------------------------------------------------------------------
# corpus generation
# ---------------------------------------------------------------------------
def gen_playout_positions(rng, n_playouts, positions):
    """Random self-play; record every position visited (mover's frame)."""
    env = OthelloEnv(board_size=N)
    for _ in range(n_playouts):
        obs = env.reset()
        done = False
        while not done:
            board_rel = obs["board"]  # already relative to current player
            me, opp = board_to_masks(board_rel, 1)  # rel: +1 already == me
            positions.add((me, opp))
            legal = obs["legal_actions"]
            action = rng.choice(legal)
            obs, _, done, _ = env.step(action)
        # final terminal position too
        me, opp = board_to_masks(obs["board"], 1)
        positions.add((me, opp))


def gen_random_boards(rng, n, positions):
    """Arbitrary boards: each cell -> empty/me/opp at random. Not necessarily
    reachable, which is exactly what makes them a hard test of move-gen/flip in
    dense and edge-heavy geometries (env rule functions are pure given a board).
    """
    for _ in range(n):
        me = opp = 0
        for idx in range(CELLS):
            r = rng.random()
            bit = 1 << idx
            if r < 0.34:
                me |= bit
            elif r < 0.68:
                opp |= bit
            # else empty
        positions.add((me, opp))


def gen_crafted(positions):
    # initial position
    me0 = (1 << (2 * N + 2)) | (1 << (3 * N + 3))
    opp0 = (1 << (2 * N + 3)) | (1 << (3 * N + 2))
    positions.add((me0, opp0))
    # forced pass: me (0,1), opp (0,0) -> me must pass, opp can move
    positions.add((1 << 1, 1 << 0))
    # full board, all mine -> terminal
    positions.add(((1 << CELLS) - 1, 0))
    # empty board -> both pass -> terminal
    positions.add((0, 0))


def cmd_gen(args):
    rng = random.Random(args.seed)
    positions = set()
    gen_crafted(positions)
    gen_playout_positions(rng, args.playouts, positions)
    gen_random_boards(rng, args.random, positions)
    with open(args.out, "w") as f:
        f.write("# id me opp   (mover's frame; me/opp decimal uint64)\n")
        for i, (me, opp) in enumerate(sorted(positions)):
            f.write(f"{i} {me} {opp}\n")
    print(f"wrote {len(positions)} unique positions to {args.out}",
          file=sys.stderr)


def cmd_oracle(args):
    env = OthelloEnv(board_size=N)
    out = sys.stdout
    with open(args.infile) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pid_s, me_s, opp_s = line.split()
            oracle_answers(env, int(me_s), int(opp_s), int(pid_s), out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gen")
    g.add_argument("--out", default="positions.txt")
    g.add_argument("--playouts", type=int, default=2000)
    g.add_argument("--random", type=int, default=3000)
    g.add_argument("--seed", type=int, default=0)
    g.set_defaults(func=cmd_gen)

    o = sub.add_parser("oracle")
    o.add_argument("--in", dest="infile", default="positions.txt")
    o.set_defaults(func=cmd_oracle)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
