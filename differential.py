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
import math
import random
import sys

import numpy as np
from environment import OthelloEnv
from minimax_agent import MinimaxAgent, WIN_BASE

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


# ===========================================================================
# STEP 2 additions: WLD/EXACT solver corpus + value oracle (plan §10 step 2)
# ===========================================================================
def empties_of(me, opp):
    return CELLS - bin(me | opp).count("1")


def _collect_playout_positions(rng, n_playouts, want_empties,
                               near_lo, near_hi, buckets, forced_pass):
    """Run random self-play; bucket visited positions (mover's frame) by empty
    count. Also harvest forced-pass and near-terminal positions. want_empties is
    the inclusive [lo, hi] main band; near_[lo,hi] is the near-terminal band."""
    env = OthelloEnv(board_size=N)
    lo, hi = want_empties
    for _ in range(n_playouts):
        obs = env.reset()
        done = False
        while not done:
            board_rel = obs["board"]            # relative to current player
            me, opp = board_to_masks(board_rel, 1)
            e = empties_of(me, opp)
            legal = obs["legal_actions"]
            if lo <= e <= hi:
                buckets.setdefault(e, set()).add((me, opp))
            if near_lo <= e <= near_hi:
                buckets.setdefault(e, set()).add((me, opp))
            # forced pass: only legal action is PASS, game not over
            if len(legal) == 1 and legal[0] == PASS:
                forced_pass.add((me, opp))
            action = rng.choice(legal)
            obs, _, done, _ = env.step(action)
        # terminal position too (a few empties may remain)
        me, opp = board_to_masks(obs["board"], 1)
        e = empties_of(me, opp)
        if e <= near_hi:
            buckets.setdefault(e, set()).add((me, opp))


def cmd_gensolve(args):
    """Corpus for the solver differential test: positions filtered to the main
    empty band (default 8-12), plus near-terminal (1-4) and forced-pass cases,
    plus the crafted edge cases. One 'id me opp' line each, deduplicated."""
    rng = random.Random(args.seed)
    buckets = {}
    forced_pass = set()
    _collect_playout_positions(
        rng, args.playouts, (args.lo, args.hi),
        args.near_lo, args.near_hi, buckets, forced_pass)

    positions = set()

    # main band: sample up to per_empty positions at each empty count so the
    # oracle (pure Python, ~1 s at 12 empties) stays fast and balanced.
    for e in range(args.lo, args.hi + 1):
        pool = sorted(buckets.get(e, set()))
        rng.shuffle(pool)
        for p in pool[:args.per_empty]:
            positions.add(p)

    # near-terminal band: take everything (cheap) up to a cap per empty count.
    for e in range(args.near_lo, args.near_hi + 1):
        pool = sorted(buckets.get(e, set()))
        rng.shuffle(pool)
        for p in pool[:args.near_cap]:
            positions.add(p)

    # forced-pass positions (cap a handful).
    fp = sorted(forced_pass)
    rng.shuffle(fp)
    for p in fp[:args.fp_cap]:
        positions.add(p)

    # crafted edge cases (terminal + initial + the hand endgames).
    me0 = (1 << (2 * N + 2)) | (1 << (3 * N + 3))
    opp0 = (1 << (2 * N + 3)) | (1 << (3 * N + 2))
    positions.add((me0, opp0))                 # initial (32 empties -- skip? no: oracle depth ok but slow)
    positions.discard((me0, opp0))             # DROP: 32 empties would hang the pure-Python oracle
    positions.add(((1 << CELLS) - 1, 0))       # full all-me terminal
    positions.add((0, 0))                      # empty board -> double pass terminal
    # hand endgame #1: mover sweeps last cell (value +36)
    me1 = 0
    for c in range(31):
        me1 |= (1 << c)
    opp1 = (1 << 31) | (1 << 32) | (1 << 33) | (1 << 34)
    positions.add((me1, opp1))
    # hand endgame #2: mover forced to pass, opp sweeps (value -36)
    opp2 = 0
    for c in range(31):
        opp2 |= (1 << c)
    me2 = (1 << 31) | (1 << 32) | (1 << 33) | (1 << 34)
    positions.add((me2, opp2))

    with open(args.out, "w") as f:
        f.write("# id me opp   (mover's frame; me/opp decimal uint64) -- solver corpus\n")
        for i, (me, opp) in enumerate(sorted(positions)):
            f.write(f"{i} {me} {opp}\n")
    # report the empty-count histogram for sanity
    hist = {}
    for (me, opp) in positions:
        hist[empties_of(me, opp)] = hist.get(empties_of(me, opp), 0) + 1
    print(f"wrote {len(positions)} unique positions to {args.out}", file=sys.stderr)
    print("empties histogram: " +
          " ".join(f"{e}:{hist[e]}" for e in sorted(hist)), file=sys.stderr)


def cmd_gensweep(args):
    """Measure-first sweep positions: a couple of reachable positions at each
    target empty count (default 10,12,14,16)."""
    rng = random.Random(args.seed)
    targets = [int(t) for t in args.empties.split(",")]
    buckets = {}
    forced_pass = set()
    lo, hi = min(targets), max(targets)
    _collect_playout_positions(rng, args.playouts, (lo, hi), lo, lo,
                               buckets, forced_pass)
    chosen = []
    for e in targets:
        pool = sorted(buckets.get(e, set()))
        rng.shuffle(pool)
        for p in pool[:args.per_empty]:
            chosen.append((e, p))
    with open(args.out, "w") as f:
        f.write("# id me opp   (mover's frame) -- sweep positions\n")
        for i, (e, (me, opp)) in enumerate(chosen):
            f.write(f"{i} {me} {opp}\n")
    print(f"wrote {len(chosen)} sweep positions to {args.out} "
          f"(targets {targets})", file=sys.stderr)


def cmd_solveoracle(args):
    """Independent-search oracle for the EXACT margin (plan §10 step 2 (a)).

    Uses minimax_agent._negamax with a FULL window and use_tt=False (the agent's
    depth-keyed cache stores fail-soft bounds without flags, so it is only sound
    with TT off -- and value is implementation-invariant either way). Depth is
    2*empties+8: every line terminates in <= 2*empties+1 plies (each placement
    fills one empty; passes never stack), and surplus depth is free because
    terminal nodes return before the depth cutoff can fire."""
    agent = MinimaxAgent(board_size=N, use_tt=False, ordering=True)
    out = sys.stdout
    with open(args.infile) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pid_s, me_s, opp_s = line.split()
            pid, me, opp = int(pid_s), int(me_s), int(opp_s)
            depth = 2 * empties_of(me, opp) + 8
            agent.nodes = 0
            agent.cutoffs = 0
            agent.deadline = None
            agent.tt = {}
            v = agent._negamax(me, opp, depth, -math.inf, math.inf)
            if v > 0:
                margin = int(v - WIN_BASE)
            elif v < 0:
                margin = int(v + WIN_BASE)
            else:
                margin = 0
            out.write(f"{pid} VALUE {margin}\n")


# ===========================================================================
# STEP 3 addition: measure-first projection + E_exact (plan §8, §10.3)
# ===========================================================================
def _parse_sweep_table(path):
    """Read a `solver_test --sweep` table. Returns list of per-position dicts.
    Column order (matches sweep_mode): id empties exact_nodes exact_s exact_nps
    wld_nodes wld_s margin WLD. The header row (first token == 'id') and any
    blank/comment lines are skipped."""
    rows = []
    with open(path) as f:
        for line in f:
            tok = line.split()
            if len(tok) < 9 or not tok[0].lstrip("-").isdigit():
                continue  # header / blank / comment
            rows.append({
                "id":          int(tok[0]),
                "empties":     int(tok[1]),
                "exact_nodes": int(tok[2]),
                "exact_s":     float(tok[3]),
                "exact_nps":   float(tok[4]),
                "wld_nodes":   int(tok[5]),
                "wld_s":       float(tok[6]),
                "margin":      int(tok[7]),
                "wld":         tok[8],
            })
    return rows


def _aggregate_by_empties(rows):
    """Per empty count: worst (max) exact time & nodes, representative nps,
    sample count. Worst-case is the right statistic: the live agent must clear
    its HARDEST position within the move budget, not its average one."""
    agg = {}
    for r in rows:
        e = r["empties"]
        a = agg.setdefault(e, {"empties": e, "n": 0, "worst_s": 0.0,
                               "worst_nodes": 0, "nps": []})
        a["n"] += 1
        a["worst_s"] = max(a["worst_s"], r["exact_s"])
        a["worst_nodes"] = max(a["worst_nodes"], r["exact_nodes"])
        a["nps"].append(r["exact_nps"])
    for a in agg.values():
        a["med_nps"] = float(np.median(a["nps"]))
    return [agg[e] for e in sorted(agg)]


def cmd_project(args):
    """Measure-first analysis (plan §8 steps 3-5). Consumes a `--sweep` table
    and emits (a) a worst-case exact-solve-TIME table per empty count, (b)
    E_exact for the per-move limit, and (c) a full-solve node/time projection.

    E_exact is derived from the worst-case-time column against an effective
    budget of (limit - safety). The whole table is printed so that, once the
    real per-move limit is confirmed (plan §1 open-item 1 / R3), E_exact can be
    re-read directly off it with NO re-run."""
    rows = _parse_sweep_table(args.infile)
    if not rows:
        print("project: no data rows in " + args.infile, file=sys.stderr)
        return
    band = _aggregate_by_empties(rows)
    eff_budget = max(0.0, args.limit - args.safety)

    print("=" * 64)
    print("MEASURE-FIRST ANALYSIS  (plan \u00a78, \u00a710.3)")
    print(f"  per-move limit assumed : {args.limit:g} s   "
          f"(safety margin {args.safety:g} s  ->  effective budget "
          f"{eff_budget:g} s)")
    print(f"  cores for full solve   : {args.cores}")
    print("=" * 64)

    # ---- (a) worst-case exact-solve-time table -----------------------------
    print("\n[A] worst-case EXACT solve cost per empty count")
    print(f"  {'empties':>7} {'samples':>7} {'worst_nodes':>13} "
          f"{'worst_time_s':>13} {'med_nodes/s':>13}  {'<= budget?':>10}")
    for a in band:
        ok = "YES" if a["worst_s"] <= eff_budget else "no"
        print(f"  {a['empties']:>7} {a['n']:>7} {a['worst_nodes']:>13,} "
              f"{a['worst_s']:>13.4f} {a['med_nps']:>13,.0f}  {ok:>10}")

    # ---- (b) E_exact -------------------------------------------------------
    cleared = [a["empties"] for a in band if a["worst_s"] <= eff_budget]
    e_min, e_max = band[0]["empties"], band[-1]["empties"]
    print("\n[B] E_exact  (deepest empties cleared within the effective budget)")
    if not cleared:
        print(f"  E_exact < {e_min}  -- even the shallowest sampled band "
              f"({e_min} empties) exceeds {eff_budget:g} s.")
        print("  -> sweep SHALLOWER empties to locate the crossover.")
    elif max(cleared) == e_max:
        print(f"  E_exact >= {e_max}  -- the whole sampled band fits in "
              f"{eff_budget:g} s; crossover not yet bracketed.")
        print("  -> sweep DEEPER empties to find where worst_time exceeds "
              "the budget.")
    else:
        E = max(cleared)
        print(f"  E_exact = {E}   (worst-case {E} empties cleared in "
              f"<= {eff_budget:g} s; {E + 1} empties does not).")
        print(f"  -> book covers all my-turn positions with empties > {E} "
              f"(plan \u00a73).")
    print("  NOTE: a different confirmed limit needs NO re-run -- read E_exact")
    print("        off table [A] as the largest empties with worst_time_s")
    print("        <= (new_limit - safety).")

    # ---- (c) full-solve projection -----------------------------------------
    # Log-linear fit of worst-case node count vs empties: log(nodes) ~ k*e + b.
    es = np.array([a["empties"] for a in band], dtype=float)
    lns = np.array([math.log(max(1, a["worst_nodes"])) for a in band])
    print("\n[C] full-solve projection  (fit log(worst_nodes) ~ k*empties + b)")
    if len(band) < 2:
        print("  need >= 2 empty levels to fit a growth curve; skipping.")
        return
    k, b = np.polyfit(es, lns, 1)
    pred = k * es + b
    ss_res = float(np.sum((lns - pred) ** 2))
    ss_tot = float(np.sum((lns - lns.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    per_ply = math.exp(k)
    # representative deep throughput: median nps over the deepest 2 levels.
    deep_nps = float(np.median([n for a in band[-2:] for n in a["nps"]]))
    print(f"  per-ply node growth   : x{per_ply:.2f} per empty   "
          f"(fit R^2 = {r2:.4f})")
    print(f"  deep throughput used  : {deep_nps:,.0f} nodes/s "
          "(median over deepest 2 levels)")
    if r2 < 0.9:
        print("  WARNING: weak fit (R^2 < 0.90) -- treat the projection as an "
              "order-of-magnitude estimate only; add more sweep depth.")
    for E in args.project_to:
        proj_nodes = math.exp(k * E + b)
        t_single = proj_nodes / deep_nps if deep_nps > 0 else float("inf")
        t_cores = t_single / max(1, args.cores)
        print(f"  empties={E:>2}: ~{proj_nodes:.2e} nodes  ->  "
              f"single-thread ~{_fmt_seconds(t_single)}  |  "
              f"{args.cores}-core ~{_fmt_seconds(t_cores)}")
    print("  decision hints (plan \u00a78.4): single-thread > ~6 h -> enable "
          "multicore (technique 8);")
    print("  still over budget -> improve midgame move ordering, then lower "
          "the E_exact target.")
    print("  CAVEAT: ideal core scaling assumed; real speedup < #cores. "
          "Margins ignore symmetry (technique 5), which only helps.")


def _fmt_seconds(s):
    if s != s or s == float("inf"):
        return "inf"
    if s < 90:
        return f"{s:.1f} s"
    if s < 5400:
        return f"{s / 60:.1f} min"
    if s < 172800:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} d"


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

    # ----- step 2 subcommands -----
    gs = sub.add_parser("gensolve", help="solver differential corpus (8-12 empties + edge cases)")
    gs.add_argument("--out", default="solve_positions.txt")
    gs.add_argument("--playouts", type=int, default=4000)
    gs.add_argument("--lo", type=int, default=8)
    gs.add_argument("--hi", type=int, default=12)
    gs.add_argument("--per-empty", dest="per_empty", type=int, default=35)
    gs.add_argument("--near-lo", dest="near_lo", type=int, default=1)
    gs.add_argument("--near-hi", dest="near_hi", type=int, default=4)
    gs.add_argument("--near-cap", dest="near_cap", type=int, default=10)
    gs.add_argument("--fp-cap", dest="fp_cap", type=int, default=15)
    gs.add_argument("--seed", type=int, default=0)
    gs.set_defaults(func=cmd_gensolve)

    gw = sub.add_parser("gensweep", help="measure-first sweep positions")
    gw.add_argument("--out", default="sweep_positions.txt")
    gw.add_argument("--playouts", type=int, default=6000)
    gw.add_argument("--empties", default="10,12,14,16")
    gw.add_argument("--per-empty", dest="per_empty", type=int, default=2)
    gw.add_argument("--seed", type=int, default=0)
    gw.set_defaults(func=cmd_gensweep)

    so = sub.add_parser("solveoracle", help="independent-search EXACT margin oracle")
    so.add_argument("--in", dest="infile", default="solve_positions.txt")
    so.set_defaults(func=cmd_solveoracle)

    pj = sub.add_parser("project",
                        help="measure-first analysis: worst-case-time table, "
                             "E_exact, full-solve projection")
    pj.add_argument("--in", dest="infile", default="sweep_measure.txt",
                    help="a `solver_test --sweep` output table")
    pj.add_argument("--limit", type=float, default=15.0,
                    help="assumed per-move time limit in seconds (plan R3)")
    pj.add_argument("--safety", type=float, default=2.0,
                    help="seconds reserved under the limit (plan \u00a77)")
    pj.add_argument("--cores", type=int, default=24,
                    help="cores assumed for the offline full solve")
    pj.add_argument("--project-to", dest="project_to", type=int, nargs="+",
                    default=[30, 32],
                    help="empty counts to project the full-solve cost to "
                         "(initial 6x6 position has 32 empties)")
    pj.set_defaults(func=cmd_project)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
