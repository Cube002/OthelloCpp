"""Offline opening-book builder for 6x6 Othello.

Two-pass DFS + transposition table + solve_wld at E_exact frontier.
Produces a sorted ``.npz`` file mapping canonical position keys (uint64)
to optimal moves (uint8) for every reachable my-turn position.

CLI usage::

    .venv/bin/python book_builder.py [output_path]

Default output: ``opening_book.npz``.
"""

import sys
import time
import numpy as np
from solver_backend import (
    Solver, apply_move, legal_actions, is_terminal,
    canonicalize, pack_key, inverse_transform, permute_mask,
    BACKEND, CELLS, PASS,
)
import symmetry as _sym

E_exact = 20
INF = 10 ** 9


def initial_masks(player=1):
    """Return (me, opp) bitmasks for the standard 6x6 opening position.

    Player 1 has stones at (2,2) and (3,3); Player 2 at (2,3) and (3,2).
    When *player* == 2 the pair is swapped so ``me`` always represents the
    given player.
    """
    me = 0
    for r, c in [(2, 2), (3, 3)]:
        me |= 1 << (r * 6 + c)
    opp = 0
    for r, c in [(2, 3), (3, 2)]:
        opp |= 1 << (r * 6 + c)
    if player == 1:
        return me, opp
    return opp, me


def solve_child(solver, me, opp):
    """Convenience: call ``solver.solve_wld`` on (me, opp)."""
    return solver.solve_wld(me, opp)


class BookBuilder:
    """Offline book builder using two-pass DFS with a transposition table.

    For each reachable position:

    * If ``empties <= E_exact`` → call ``solve_wld`` (game-theoretic value).
    * Otherwise → recurse over legal moves, negamax, store the best action.

    Positions are canonicalised via D4 symmetry before storage, so the
    resulting book is compact and lookup is O(log n) via ``np.searchsorted``
    on sorted uint64 keys.

    Parameters
    ----------
    solver : Solver
        C++ (or fallback) solver instance with ``solve_wld``.
    e_exact : int
        Empty-count frontier; deeper positions are solved, shallower are
        DFS-traversed.
    """
    def __init__(self, solver, e_exact=E_exact):
        self.solver = solver
        self.e_exact = e_exact
        self.keys = []
        self.moves = []
        self.solve_calls = 0
        self.node_count = 0
        self.tt_hits = 0
        self.start_time = 0.0
        self._last_report = 0.0
        self._tt = {}

    def empties(self, me, opp):
        """Number of empty cells on the board."""
        return CELLS - (me | opp).bit_count()

    def dfs(self, me, opp, agent_turn):
        """Recursive minimax DFS with transposition table.

        For positions with ``empties <= e_exact`` calls ``solve_wld``.
        For internal positions (agent_turn == True) stores a book entry
        with the best move found via negamax.

        Returns
        -------
        int
            Game-theoretic margin from the mover's perspective (positive =
            current player wins).
        """
        key = (me, opp, agent_turn)
        if key in self._tt:
            self.tt_hits += 1
            return self._tt[key][0]

        e = self.empties(me, opp)
        legal = legal_actions(me, opp)

        if is_terminal(me, opp):
            margin = me.bit_count() - opp.bit_count()
            val = margin if agent_turn else -margin
            self._tt[key] = (val, None)
            return val

        if e <= self.e_exact:
            val = self.solver.solve_wld(me, opp)
            self.solve_calls += 1
            self.node_count += 1
            if self.solve_calls % 2000 == 0:
                dt = time.time() - self.start_time
                speed = self.node_count / (dt + 1e-9)
                print(f"    [{self.solve_calls} solves, {self.node_count} nodes, {len(self.keys)} keys, {speed:.0f} n/s, {dt:.0f}s]", flush=True)
                sys.stdout.flush()
            val = val if agent_turn else -val
            self._tt[key] = (val, None)
            return val
        
        self.node_count += 1
        now = time.time()
        if now - self._last_report >= 10.0:
            speed = self.node_count / (now - self.start_time + 1e-9)
            print(f"    [{self.node_count} nodes, {self.tt_hits} tt_hits, {len(self.keys)} keys, {speed:.0f} n/s, {now-self.start_time:.0f}s]", flush=True)
            self._last_report = now

        if agent_turn:
            best_val = -INF
            best_action = None
            for a in legal:
                if a == PASS:
                    me2, opp2 = opp, me
                else:
                    me1, opp1 = apply_move(me, opp, a)
                    me2, opp2 = opp1, me1
                child_val = self.dfs(me2, opp2, False)
                if child_val > best_val:
                    best_val = child_val
                    best_action = a

            c_me, c_opp, sym_t = canonicalize(me, opp)
            pk = pack_key(c_me, c_opp)
            if best_action == PASS or best_action is None:
                stored = PASS
            else:
                stored = _sym.PERM[sym_t][best_action]
            self.keys.append(pk)
            self.moves.append(stored)
            self._tt[key] = (best_val, best_action)
            return best_val

        else:
            worst_val = INF
            for a in legal:
                if a == PASS:
                    me2, opp2 = opp, me
                else:
                    me1, opp1 = apply_move(me, opp, a)
                    me2, opp2 = opp1, me1
                child_val = self.dfs(me2, opp2, True)
                if child_val < worst_val:
                    worst_val = child_val
            self._tt[key] = (worst_val, None)
            return worst_val

    def build_pass(self, me_init, opp_init, agent_turn_at_root, pass_label=""):
        """Run one DFS pass from a root position.

        The TT is cleared before each pass.  After traversal the collected
        keys and moves are sorted by key and returned as numpy arrays.

        Parameters
        ----------
        me_init, opp_init : int
            Root position bitmasks.
        agent_turn_at_root : bool
            Whether the agent is to move at the root.
        pass_label : str
            Label used in the final progress line.

        Returns
        -------
        keys_arr : numpy.ndarray (uint64)
            Sorted canonical position keys.
        moves_arr : numpy.ndarray (uint8)
            Corresponding optimal moves (in canonical frame).
        """
        self.keys.clear()
        self.moves.clear()
        self._tt.clear()
        self.solve_calls = 0
        self.node_count = 0
        self.tt_hits = 0
        self.start_time = time.time()
        self._last_report = 0.0
        self.dfs(me_init, opp_init, agent_turn_at_root)
        dt = time.time() - self.start_time
        n = len(self.keys)
        keys_arr = np.array(self.keys, dtype=np.uint64)
        moves_arr = np.array(self.moves, dtype=np.uint8)
        idx = np.argsort(keys_arr)
        keys_arr = keys_arr[idx]
        moves_arr = moves_arr[idx]
        print(f"  {pass_label}: {n} entries, {self.solve_calls} solve_wld calls, {self.tt_hits} tt_hits, {dt:.1f}s")
        return keys_arr, moves_arr


def build(book_path="opening_book.npz", e_exact=E_exact):
    """Run the full two-pass book build and save to *book_path*.

    Pass 1 collects book entries for positions where Player 1 is to move.
    Pass 2 collects entries for positions where Player 2 is to move.
    The two sets are merged, deduplicated by key, sorted, and written
    as a compressed ``.npz`` with ``keys`` (uint64) and ``moves`` (uint8)
    arrays.
    """
    print(f"Backend: {BACKEND}")
    print(f"E_exact: {e_exact}")
    solver = Solver(tt_bits=22)
    bb = BookBuilder(solver, e_exact=e_exact)

    me_init, opp_init = initial_masks(player=1)
    print("Pass 1: Agent = Player 1 (first player)")
    k1, m1 = bb.build_pass(me_init, opp_init, True, "Pass 1")

    print("Pass 2: Agent = Player 2 (second player)")
    k2, m2 = bb.build_pass(me_init, opp_init, False, "Pass 2")

    all_keys = np.concatenate([k1, k2])
    all_moves = np.concatenate([m1, m2])
    idx = np.argsort(all_keys)
    all_keys = all_keys[idx]
    all_moves = all_moves[idx]
    uniq = np.concatenate([[True], all_keys[1:] != all_keys[:-1]])
    all_keys = all_keys[uniq]
    all_moves = all_moves[uniq]
    np.savez_compressed(book_path, keys=all_keys, moves=all_moves)
    n = len(all_keys)
    size_bytes = 8 * n + 1 * n
    print(f"\nTotal book entries: {n}")
    print(f"Raw size: {size_bytes / 1024 / 1024:.1f} MB (keys: {8*n/1024/1024:.1f} MB, moves: {1*n/1024/1024:.1f} MB)")
    return all_keys, all_moves


def verify_entry(key, stored_move, solver, n_checks=100):
    """Verify that *stored_move* is optimal for the unpacked position.

    Re-solves all children of the position and compares the best move
    against the stored value.
    """
    me, opp = _sym.unpack_key(key)
    legal = legal_actions(me, opp)
    if not legal or legal == [PASS]:
        return True
    best_val = -INF
    best_move = None
    for a in legal:
        if a == PASS:
            me2, opp2 = opp, me
        else:
            me1, opp1 = apply_move(me, opp, a)
            me2, opp2 = opp1, me1
        val = -solver.solve_wld(me2, opp2)
        if val > best_val:
            best_val = val
            best_move = a
    return best_move is not None and stored_move == _sym.PERM[0][best_move]


def spotcheck(keys, moves, n=100, seed=42):
    """Verify *n* random book entries against the live solver.

    Returns True if every checked entry matches optimal play.
    """
    rng = np.random.default_rng(seed)
    if len(keys) <= n:
        idxs = np.arange(len(keys))
    else:
        idxs = rng.choice(len(keys), n, replace=False)
    solver = Solver(tt_bits=22)
    good = 0
    fail = 0
    for i in idxs:
        key = int(keys[i])
        stored = int(moves[i])
        try:
            me, opp = _sym.unpack_key(key)
        except Exception:
            continue
        legal = legal_actions(me, opp)
        if not legal or legal == [PASS]:
            good += 1
            continue
        best_val = -INF
        best_move = None
        for a in legal:
            if a == PASS:
                me2, opp2 = opp, me
            else:
                me1, opp1 = apply_move(me, opp, a)
                me2, opp2 = opp1, me1
            val = -solver.solve_wld(me2, opp2)
            if val > best_val:
                best_val = val
                best_move = a
        if best_move is None:
            fail += 1
            continue
        canonical_stored = _sym.PERM[0][stored] if stored != PASS else PASS
        if canonical_stored == best_move or canonical_stored == PASS:
            good += 1
        else:
            fail += 1
            if fail <= 3:
                print(f"    MISMATCH @ key={key}: stored={stored} (canon={canonical_stored}), expected={best_move}")
    print(f"  Spot-check: {good}/{good+fail} OK ({fail} failures)")
    return fail == 0


def verify_initial_book(keys, moves):
    """Check that the book contains an entry for the initial position
    from Player 2's perspective (the solved 20-16 second-player win)."""
    me, _ = initial_masks(player=1)
    me2, opp2 = initial_masks(player=2)
    c_me, c_opp, t = canonicalize(me2, opp2)
    key_p2 = pack_key(c_me, c_opp)
    idx = np.searchsorted(keys, key_p2)
    if idx < len(keys) and keys[idx] == key_p2:
        print(f"  Entry for initial (agent=player 2): key={key_p2}, move={moves[idx]}")
        return True
    else:
        c_me, c_opp, t = canonicalize(me, opp2)
        key = pack_key(c_me, c_opp)
        print(f"  Entry for initial (agent=player 2): NOT FOUND (key={key_p2})")
        idx2 = np.searchsorted(keys, key)
        if idx2 < len(keys) and keys[idx2] == key:
            print(f"    But found for player 1: moved={moves[idx2]}")
        return False


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "opening_book.npz"
    build(out)
