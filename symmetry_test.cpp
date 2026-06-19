// symmetry_test.cpp
// ---------------------------------------------------------------------------
// Self-verification driver for symmetry.hpp (step 5a).  Compile and run:
//
//   g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 symmetry_test.cpp -o symmetry_test
//   ./symmetry_test
//
// Exits 0 on success, 1 on failure.  Prints ALL SYMMETRY CHECKS PASSED.
//
// Checks (same as symmetry.py self-verification):
//   1. Permutation table integrity (bijection + inverse round-trip)
//   2. Value invariance under all 8 symmetries (via solver::Solver)
//   3. Canonical form consistency (all 8 symmetric variants → same key)
//   4. Base-3 round-trip on random positions
//   5. Determinism of canonicalize
// ---------------------------------------------------------------------------
#include "symmetry.hpp"
#include "solver.hpp"

#include <iostream>
#include <iomanip>
#include <random>
#include <string>
#include <cstdint>

using namespace bb6;
using namespace sym;

static int g_fail = 0;

static void check(bool cond, const std::string& msg) {
    if (!cond) { std::cerr << "  [FAIL] " << msg << "\n"; ++g_fail; }
}

// Generate a random (me, opp) with exactly `empties` empty cells.
// Disc distribution is roughly balanced.
static void random_position(uint64_t& me, uint64_t& opp, int empties,
                            std::mt19937& rng) {
    int cells[CELLS];
    for (int i = 0; i < CELLS; ++i) cells[i] = i;
    std::shuffle(cells, cells + CELLS, rng);

    me = opp = 0;
    int n_discs = CELLS - empties;
    int n_me = n_discs / 2;
    int n_opp = n_discs - n_me;
    for (int i = 0; i < n_me; ++i) me |= uint64_t(1) << cells[i];
    for (int i = n_me; i < n_me + n_opp; ++i) opp |= uint64_t(1) << cells[i];
}

// Sign of a signed value: +1 / 0 / -1.
static int sgn(long long v) { return (v > 0) - (v < 0); }

int main() {
    std::mt19937 rng(42);   // fixed seed for reproducibility

    // =====================================================================
    // [1] Permutation table integrity
    // =====================================================================
    std::cout << "  [1] Permutation table integrity ... " << std::flush;
    for (int t = 0; t < N_SYMS; ++t) {
        // Bijection: every destination 0..35 appears exactly once.
        bool seen[CELLS] = {false};
        for (int src = 0; src < CELLS; ++src) {
            int dst = PERM[t][src];
            check(dst >= 0 && dst < CELLS,
                  "PERM[" + std::to_string(t) + "][" +
                  std::to_string(src) + "] out of range");
            check(!seen[dst],
                  "PERM[" + std::to_string(t) + "] collision at " +
                  std::to_string(dst));
            seen[dst] = true;
        }
        // Inverse round-trip: applying PERM[t] then PERM[SYM_INV[t]] yields
        // original for every cell.
        for (int src = 0; src < CELLS; ++src) {
            int dst = PERM[t][src];
            int back = PERM[SYM_INV[t]][dst];
            check(back == src,
                  "perm[" + std::to_string(t) + "] o inv[" +
                  std::to_string(SYM_INV[t]) + "] fails at src=" +
                  std::to_string(src));
        }
        // Direct identity composition.
        for (int src = 0; src < CELLS; ++src) {
            int composed = PERM[t][PERM[SYM_INV[t]][src]];
            check(composed == src,
                  "PERM[t][PERM[SYM_INV[t]][src]] != src for t=" +
                  std::to_string(t));
        }
    }
    std::cout << "PASS\n";

    // =====================================================================
    // [2] Value invariance under all 8 symmetries
    // =====================================================================
    std::cout << "  [2] Value invariance under symmetry ... " << std::flush;
    {
        solver::Solver solver(22);
        solver.set_use_tt(true);
        solver.set_ordering(true);

        for (int trial = 0; trial < 10; ++trial) {
            uint64_t me, opp;
            random_position(me, opp, rng() % 13 + 8, rng);  // 8..20 empties

            if (is_terminal(me, opp)) { --trial; continue; }

            int ref = solver.solve_wld(me, opp);
            int ref_sgn = sgn(ref);

            for (int t = 0; t < N_SYMS; ++t) {
                auto [mt, ot] = apply_symmetry(me, opp, t);
                int v = solver.solve_wld(mt, ot);
                int v_sgn = sgn(v);
                check(v_sgn == ref_sgn,
                      "sign mismatch at trial " + std::to_string(trial) +
                      " transform " + std::to_string(t) +
                      " ref_sgn=" + std::to_string(ref_sgn) +
                      " got_sgn=" + std::to_string(v_sgn));
            }
        }
    }
    std::cout << "PASS\n";

    // =====================================================================
    // [3] Canonical form consistency
    // =====================================================================
    std::cout << "  [3] Canonical form consistency ... " << std::flush;
    for (int trial = 0; trial < 10; ++trial) {
        uint64_t me, opp;
        random_position(me, opp, rng() % 13 + 8, rng);

        uint64_t canon_key = UINT64_MAX;
        for (int t = 0; t < N_SYMS; ++t) {
            auto [mt, ot] = apply_symmetry(me, opp, t);
            auto [cm, co, ct] = canonicalize(mt, ot);
            uint64_t ck = pack_key(cm, co);
            if (canon_key == UINT64_MAX) canon_key = ck;
            check(ck == canon_key,
                  "canonical key differs at trial " + std::to_string(trial) +
                  " transform " + std::to_string(t) +
                  " key=" + std::to_string(ck) +
                  " expected=" + std::to_string(canon_key));
        }
    }
    std::cout << "PASS\n";

    // =====================================================================
    // [4] Base-3 round-trip
    // =====================================================================
    std::cout << "  [4] Base-3 round-trip ... " << std::flush;
    for (int trial = 0; trial < 100; ++trial) {
        uint64_t me, opp;
        random_position(me, opp, rng() % 37, rng);  // 0..36 empties

        uint64_t key = pack_key(me, opp);
        auto [me2, opp2] = unpack_key(key);
        check(me == me2 && opp == opp2,
              "round-trip failure at trial " + std::to_string(trial));
    }
    std::cout << "PASS\n";

    // =====================================================================
    // [5] Determinism
    // =====================================================================
    std::cout << "  [5] Determinism ... " << std::flush;
    for (int trial = 0; trial < 20; ++trial) {
        uint64_t me, opp;
        random_position(me, opp, rng() % 13 + 8, rng);

        auto [cm1, co1, ct1] = canonicalize(me, opp);
        auto [cm2, co2, ct2] = canonicalize(me, opp);
        check(cm1 == cm2 && co1 == co2 && ct1 == ct2,
              "non-deterministic at trial " + std::to_string(trial));
    }
    std::cout << "PASS\n";

    // =====================================================================
    // Summary
    // =====================================================================
    std::cout << "\n";
    if (g_fail == 0) {
        std::cout << "ALL SYMMETRY CHECKS PASSED\n";
        return 0;
    } else {
        std::cerr << g_fail << " FAILURES\n";
        return 1;
    }
}
