You are continuing a 6×6 Othello opening-book + exact-solver project (C++ core,
pybind11 later). This is STEP 2 of §10 of the attached plan: the αβ win/loss/draw
solver + Zobrist transposition table + move ordering (plan techniques 2, 3, 4, 6).
Read othello_6x6_book_plan.md first — especially §0 (solved-game facts), §4
(techniques 2–6), §6 (Zobrist for the TT, base-3 is for the book, not here), §8
(measure-first), §9 R5, §10. Then read bitboard6.hpp for the exact API you build on.

Environment: WSL2 + VS Code, conda env "OthelloCpp", g++ 13 (-std=c++17). You have
bash/python/g++ in your container — BUILD AND RUN THE VERIFICATION YOURSELF before
delivering, the way step 1 was verified. Deliver only code you've compiled clean
under -Wall -Wextra -Wpedantic and run green.

CURRENT STATE — STEP 1 IS DONE AND VERIFIED. DO NOT MODIFY OR RE-VERIFY THE CORE.
bitboard6.hpp passed differential testing vs the array-based OthelloEnv:
  [selftest] all checks passed
  DIFFERENTIAL TEST: PASS (58776 positions, 480553 checks)
Treat it as frozen. If you believe you've found a real bug in it, STOP and flag it
rather than editing — don't silently change the foundation.

bitboard6.hpp API (namespace bb6), all mover-relative, bit = row*6+col:
  constexpr N=6, CELLS=36, FULL=(1<<36)-1, PASS=36;  cell_bit(r,c)
  uint64_t gen_moves(me,opp)                 -> bitmask of legal placing squares (0 => pass)
  void apply_move(me,opp,pos_bit,&meO,&oppO) -> result IN THE MOVER'S FRAME (no side swap)
  void apply_move_cell(me,opp,cell,&meO,&oppO)
  bool has_move(me,opp);  bool is_terminal(me,opp)  // both sides no move
  int  count(x)
  vector<int> legal_actions(me,opp)          // ascending cells, or {36} if none
  int  popcount64(uint64_t); int ctz64(uint64_t)   // PORTABILITY SHIM — reuse these

Invariants you must respect (apply does NOT swap sides):
  - after placing move m from (me,opp): the opponent's next node is (oppO, meO)
  - a pass leads to (opp, me) with boards unchanged
  - terminal margin from side-to-move = count(me) - count(opp)
Correct negamax skeleton (mirrors minimax_agent._negamax — pass handling is the
main correctness trap, get it exactly right):
  moves = gen_moves(me,opp)
  if moves==0:
     if gen_moves(opp,me)==0: return terminal_margin(me,opp)   # double pass -> game over
     else: return -negamax(opp, me, ...)                       # forced pass, no board change
  else: for each move -> apply -> child=(oppO,meO); val=-negamax(child,...)

SCOPE OF THIS STEP — do exactly this, nothing more:
1. solver.hpp (or .cpp): negamax + alpha-beta over bb6, with
   - EXACT mode: full window, terminal score = signed disc diff (count(me)-count(opp));
     root value = optimal margin under optimal play (sign = WLD). Used for testing.
   - WLD mode: narrow window that proves only the sign (prunes hard). Used for the
     perf sweep / later the book.
   - Zobrist TT: std::mt19937_64 with a FIXED seed (deterministic), keyed on (me,opp);
     store value + bound flag (exact/lower/upper) + best move; replace-by-depth.
     Reuse popcount64/ctz64 — no new raw __builtin_*/MSVC intrinsics, stay portable.
   - Move ordering: TT best-move first -> corner priority -> mobility / fastest-first
     (minimize opponent mobility). Parity ordering optional.
2. A test harness proving the solver is correct (see TESTING below).
3. A measure-first sweep (§8): exact-solve a handful of positions at empties
   ~10/12/14 (and 16 if it finishes), report nodes, time, nodes/s, and the value.
   This fixes the E_exact estimate and doubles as a perf regression check.
4. A run_solver.sh and the exact commands to reproduce, analogous to the existing run.sh.

TESTING — this is required; the user explicitly needs a way to verify your output.
Mirror the step-1 differential pattern (tagged answer lines, byte-identical diff):
  (a) PRIMARY: differential vs minimax_agent.py (an INDEPENDENT search implementation;
      game value is implementation-invariant, so this is decisive). For a corpus of
      positions with few empties, your C++ EXACT solver's margin must equal the oracle's.
      Oracle call: build (me,opp), set agent.nodes=0; agent.deadline=None; agent.tt={};
      v = agent._negamax(me, opp, depth, -inf, +inf) with depth generous enough to reach
      terminal despite passes (e.g. empties+8). Extract margin from v:
        v>0 -> margin = v - WIN_BASE ; v<0 -> margin = v + WIN_BASE ; v==0 -> 0
        (WIN_BASE = 1_000_000). Emit "<id> VALUE <margin>" on both sides; diff.
      Corpus: extend differential.py to generate ~150–300 positions filtered to
      8–12 empties (12 empties ≈ 1 s each in pure Python per §2, so keep counts sane),
      plus a few forced-pass and near-terminal positions.
  (b) INVARIANTS (cheap, in C++): WLD-mode sign == EXACT-mode sign on every corpus
      position; TT-on value == TT-off value on every position (TT changes speed, never
      result). Both must hold for all positions.
  (c) HARDCODED selftests: a few tiny endgames (1–4 empties) whose value is obvious by
      hand, asserted like the existing --selftest.
  Acceptance bar: empty diff on (a), all (b)/(c) green, sweep prints node rates.

DO NOT in this step: no pybind11 (step 4), no symmetry/D4 canonicalization (defer to
step 5 — use a plain Zobrist TT now; note that node counts will be ~up-to-8× higher than
the eventual symmetric version, which makes the §8 projection conservative, which is fine),
no book builder (step 5), no multicore (step 7), no NegaScout/PVS. Do NOT attempt to solve
from the initial position (32 empties = hours; that's the step-6 validation, not now).
The full-game 20–16 second-player win is the eventual oracle, not a test for this step.

Deliver: the new source files, the extended differential.py, run_solver.sh, a short note
on the measured node rates and the resulting E_exact estimate, and confirmation you ran
the verification green in your container. Stop after step 2 is verified — do not start step 3+.