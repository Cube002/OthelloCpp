"""Tournament agent for 6x6 Othello with book + live-solve + heuristic.

Three-tier action selection:

1. **Book lookup** — if the position is in the precomputed opening book,
   return the stored optimal move (fastest path).
2. **Live solve** — if ``empties <= E_exact``, solve to terminal via
   ``solve_wld`` and return the optimal move.
3. **Heuristic fallback** — for positions that are too deep for the book
   and too shallow for the solver, use a hand-crafted score based on
   corners, edges, and flip count.

The agent conforms to the competition interface::

    agent = StudentAgent(board_size=6, checkpoint_path="opening_book.npz")
    action = agent.select_action(observation)
"""

import time
import numpy as np
from solver_backend import (
    Solver, apply_move, legal_actions, count, is_terminal, gen_moves,
    canonicalize, pack_key, inverse_transform, permute_mask,
    BACKEND, CELLS, PASS,
)
import symmetry as _sym

E_exact = 20
INF = 10 ** 9

CORNER = {0, 5, 30, 35}


class StudentAgent:
    """Three-tier Othello agent with book lookup, live solver, and heuristic.

    Parameters
    ----------
    board_size : int
        Board side length (must be 6 for the shipped book/solver).
    checkpoint_path : str or None
        Path to a ``.npz`` file with ``keys`` (uint64) and ``moves`` (uint8)
        arrays produced by :func:`book_builder.build`.  If None the agent
        works with live solve + heuristic only.
    """
    def __init__(self, board_size=6, checkpoint_path=None):
        self.board_size = board_size
        self.cells = board_size * board_size
        self.pass_action = self.cells
        self.keys = None
        self.moves = None
        self.solver = Solver(tt_bits=22)
        if checkpoint_path:
            self.load_book(checkpoint_path)

    def load_book(self, path):
        """Load a precomputed opening book from *path* (``.npz`` format)."""
        data = np.load(path)
        self.keys = data["keys"]
        self.moves = data["moves"]

    def _obs_to_masks(self, observation):
        """Convert a 2D observation board to (me, opp) bitmasks (mover's frame)."""
        board = observation["board"]
        me = opp = 0
        for r in range(self.board_size):
            for c in range(self.board_size):
                v = int(board[r, c])
                if v == 0:
                    continue
                bit = 1 << (r * self.board_size + c)
                if v == 1:
                    me |= bit
                else:
                    opp |= bit
        return me, opp

    def _heuristic_move(self, me, opp, legal):
        """Heuristic move selection (fallback when book and solver both skip).

        Scores legal moves by: corner occupancy (highest weight),
        edge proximity (medium weight), and number of discs flipped.
        """
        best = None
        best_score = -INF
        for a in legal:
            if a == self.pass_action:
                continue
            score = 0
            if a in CORNER:
                score += 100
            else:
                r, c = divmod(a, self.board_size)
                if r == 0 or r == self.board_size - 1 or c == 0 or c == self.board_size - 1:
                    score += 10
            me1, opp1 = apply_move(me, opp, a)
            flips = count(opp) - count(opp1)
            score += flips * 2
            if score > best_score:
                best_score = score
                best = a
        return best if best is not None else legal[0]

    def select_action(self, observation):
        """Return the best action for the current observation.

        Tier 1 — book lookup: if the canoncalised position key exists in
        the loaded book, return the stored move (transformed back to the
        current symmetry frame).

        Tier 2 — live solve: if ``empties <= E_exact``, try every legal
        move and choose the one with the best ``-solve_wld(child)`` value.

        Tier 3 — heuristic: fall back to corner/edge/flip-count scoring.

        Parameters
        ----------
        observation : dict
            Must contain ``board`` (N×N array), ``legal_actions`` (list of
            int), and implicitly ``current_player`` through the board layout
            (mover's frame).

        Returns
        -------
        int
            The chosen action (cell index 0-35 or 36 for pass).
        """
        legal = observation["legal_actions"]
        if self.pass_action in legal and len(legal) == 1:
            return self.pass_action

        me, opp = self._obs_to_masks(observation)
        e = CELLS - count(me | opp)

        c_me, c_opp, sym_t = canonicalize(me, opp)
        key = pack_key(c_me, c_opp)

        if self.keys is not None:
            idx = np.searchsorted(self.keys, key)
            if idx < len(self.keys) and self.keys[idx] == key:
                stored = int(self.moves[idx])
                if stored == PASS:
                    act = self.pass_action
                else:
                    act = inverse_transform(stored, sym_t)
                if act in legal:
                    return act

        if e <= E_exact:
            best_val = -INF
            best_move = legal[0] if legal[0] != self.pass_action else self.pass_action
            for a in legal:
                if a == self.pass_action:
                    me2, opp2 = opp, me
                else:
                    me1, opp1 = apply_move(me, opp, a)
                    me2, opp2 = opp1, me1
                val = -self.solver.solve_wld(me2, opp2)
                if val > best_val:
                    best_val = val
                    best_move = a
            if best_move in legal:
                return best_move

        return self._heuristic_move(me, opp, legal)
