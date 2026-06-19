// symmetry_bench.cpp
// ---------------------------------------------------------------------------
// Microbenchmark for symmetry operations (step 5a).  Measures throughput of
// the hot-path functions the book builder calls most: canonicalize, pack_key,
// unpack_key, permute_mask, apply_symmetry.
//
// Compile & run:
//   g++ -std=c++17 -Wall -Wextra -Wpedantic -O2 -march=native
//       symmetry_bench.cpp -o symmetry_bench
//   ./symmetry_bench
// ---------------------------------------------------------------------------
#include "symmetry.hpp"
#include "bitboard6.hpp"

#include <algorithm>
#include <iostream>
#include <iomanip>
#include <random>
#include <chrono>
#include <string>
#include <cstdint>

using namespace bb6;
using namespace sym;

// Generate random (me, opp) with exactly `empties` empty cells.
static void random_position(uint64_t& me, uint64_t& opp, int empties,
                            std::mt19937& rng) {
    int cells[CELLS];
    for (int i = 0; i < CELLS; ++i) cells[i] = i;
    std::shuffle(cells, cells + CELLS, rng);
    me = opp = 0;
    int n_discs = CELLS - empties;
    int n_me = n_discs / 2;
    for (int i = 0; i < n_me; ++i) me |= uint64_t(1) << cells[i];
    for (int i = n_me; i < n_discs; ++i) opp |= uint64_t(1) << cells[i];
}

// Timer helper.
using Clock = std::chrono::steady_clock;

static double elapsed_s(Clock::time_point t0, Clock::time_point t1) {
    return std::chrono::duration<double>(t1 - t0).count();
}

static void bench(const std::string& label, uint64_t& result_out,
                  int batch_size, int reps,
                  void (*func)(uint64_t me, uint64_t opp, uint64_t& out)) {
    // Prepare positions (reuse across reps to avoid RNG noise).
    std::mt19937 rng(42);
    std::vector<uint64_t> me_v(batch_size), opp_v(batch_size), out_v(batch_size);
    for (int i = 0; i < batch_size; ++i) {
        random_position(me_v[i], opp_v[i], rng() % 29 + 4, rng);  // 4..32 empties
    }

    double best = 1e99;
    for (int r = 0; r < reps; ++r) {
        auto t0 = Clock::now();
        for (int i = 0; i < batch_size; ++i) {
            func(me_v[i], opp_v[i], out_v[i]);
        }
        auto t1 = Clock::now();
        double dt = elapsed_s(t0, t1);
        if (dt < best) best = dt;
    }

    double ops = double(batch_size) / best;
    double ns = best / double(batch_size) * 1e9;
    result_out = out_v[0];   // prevent optimisation of the output
    std::cout << std::left << std::setw(30) << label
              << std::right
              << std::setw(12) << std::fixed << std::setprecision(0) << ops
              << " ops/s"
              << std::setw(10) << std::fixed << std::setprecision(1) << ns
              << " ns/op\n";
}

// Wrappers for the bench template.
static void wrap_canonicalize(uint64_t me, uint64_t opp, uint64_t& out) {
    auto [cm, co, ct] = canonicalize(me, opp);
    out = pack_key(cm, co);   // canonical key as output
}

static void wrap_pack_key(uint64_t me, uint64_t opp, uint64_t& out) {
    out = pack_key(me, opp);
}

static void wrap_unpack_key(uint64_t me, uint64_t opp, uint64_t& out) {
    uint64_t key = pack_key(me, opp);   // need a key to unpack
    auto [m2, o2] = unpack_key(key);
    out = m2 ^ o2;   // combine so it's not optimised away
}

static void wrap_permute_mask(uint64_t me, uint64_t, uint64_t& out) {
    out = permute_mask(me, 1);   // rot90 on me
}

static void wrap_apply_sym(uint64_t me, uint64_t opp, uint64_t& out) {
    auto [m2, o2] = apply_symmetry(me, opp, 3);  // rot270
    out = m2 ^ o2;
}

int main() {
    std::mt19937 rng(42);

    // =====================================================================
    // Correctness gate (same checks as symmetry_test, abbreviated)
    // =====================================================================
    std::cout << "--- correctness gate ---\n";
    bool ok = true;

    // Perm bijection + inverse
    for (int t = 0; t < N_SYMS; ++t) {
        bool seen[CELLS] = {false};
        for (int src = 0; src < CELLS; ++src) {
            int dst = PERM[t][src];
            if (dst < 0 || dst >= CELLS || seen[dst]) { ok = false; break; }
            seen[dst] = true;
        }
        for (int src = 0; src < CELLS; ++src) {
            if (PERM[t][PERM[SYM_INV[t]][src]] != src) { ok = false; break; }
        }
    }
    // Base-3 round-trip on 20 random positions
    for (int i = 0; i < 20; ++i) {
        uint64_t me, opp;
        random_position(me, opp, rng() % 37, rng);
        auto [m2, o2] = unpack_key(pack_key(me, opp));
        if (me != m2 || opp != o2) { ok = false; break; }
    }
    // Canonicalize determinism
    for (int i = 0; i < 10; ++i) {
        uint64_t me, opp;
        random_position(me, opp, rng() % 13 + 8, rng);
        auto [a, b, c] = canonicalize(me, opp);
        auto [d, e, f] = canonicalize(me, opp);
        if (a != d || b != e || c != f) { ok = false; break; }
    }

    if (ok) {
        std::cout << "  ALL CHECKS PASSED\n\n";
    } else {
        std::cout << "  FAILED — aborting.\n";
        return 1;
    }

    // =====================================================================
    // Microbenchmarks
    // =====================================================================
    std::cout << "--- symmetry throughput (" << N_SYMS
              << " transforms, random 4–32 empties) ---\n";

    const int BATCH = 100000;
    const int REPS  = 5;

    uint64_t dummy = 0;

    bench("canonicalize + pack_key",  dummy, BATCH, REPS, wrap_canonicalize);
    bench("pack_key (key only)",       dummy, BATCH, REPS, wrap_pack_key);
    bench("unpack_key (key->masks)",   dummy, BATCH, REPS, wrap_unpack_key);
    bench("permute_mask (single)",     dummy, BATCH, REPS, wrap_permute_mask);
    bench("apply_symmetry (me+opp)",   dummy, BATCH, REPS, wrap_apply_sym);

    std::cout << "\n(dummy output to prevent dead-code elimination: "
              << dummy << ")\n";

    return 0;
}
