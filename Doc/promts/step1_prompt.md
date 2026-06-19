I'm building a 6×6 Othello opening-book + exact-solver agent in C++ (exposed
to Python via pybind11). I'm attaching the full project plan (v1, with §3.1
added on cross-platform build strategy) — read the whole thing first, it has
the architecture, optimizations list, storage format, and build order.
We are starting at step 1 of §10: the bitboard core. Nothing else — no search,
no TT, no pybind11 bindings yet. Just the board representation and the
operations it needs to support.
Requirements (pull these from the plan, don't reinterpret):
- 6×6 board as two 64-bit bitmasks (my, opp), per §4 technique 1. Use 6×6-native
  shift/edge masks (shift-by-6 vertical, 5/7 diagonal with column-edge guards) —
  NOT 8×8 constants adapted down.
- Move generation, flip application, pass detection, terminal detection, disc count.
- Per §3.1: write this in portable C++. No GCC/Clang-only builtins
  (__builtin_popcountll, __builtin_ctzll, etc.) used directly — wrap popcount
  and bitscan behind a small shim that branches on _MSC_VER vs GCC/Clang, since
  this same source needs to compile under both MSVC and g++ later. Set this up
  now rather than retrofitting it after the search layer is built on top.
- Plain C++ with a minimal main() test driver for now — no pybind11 yet, that's
  a later step. I want to compile and test this in isolation first.
I also need a way to check this is actually correct before I build anything on
top of it, since a bug here (wrong flip direction, wrong edge guard, off-by-one
in the shift masks) would silently corrupt everything built afterward. I have
an existing pure-Python 6×6 Othello implementation I've already used for
benchmarking (I'll paste it in this conversation). Please:
1. Implement the bitboard core as described above.
2. Propose a concrete differential-testing approach against my Python
   implementation — specifically, what positions/sequences to test (random
   playouts? specific known lines? exhaustive small cases?) and what exact
   output to compare (legal move lists? resulting boards? disc counts?) so a
   mismatch points clearly at which operation is broken.
3. Give me the test harness code (C++ side) that runs that comparison, plus
   exactly what I should run on the Python side to produce the data to diff
   against — I'll run both myself and paste back results, including any
   mismatches, for you to debug.
Don't move on to search/TT/pybind11 — stop after the bitboard core and its
tests. I want this fully verified before the next step.
[paste plan .md here]
[paste existing Python Othello implementation here - this is not the hole implementation, but only the enviroment for compatibility. Feel free to diverege from this, as the solver should be manly fast for precomputation.]

Im using WSL2 right now, so implement for C++ in WSL2.