// solver_tt_test.cpp
// ---------------------------------------------------------------------------
// Driver for symmetry-aware TT verification + benchmarking (step 6).
//
// Modes:
//   --sym-tt-self-test             correctness gate
//   --sym-tt-bench N               speed measurement (N random positions x 8)
//   --sym-tt-diff positions.txt    value correctness (mirrors solver_test --diff)
// ---------------------------------------------------------------------------
#include "solver.hpp"
#include "symmetry.hpp"

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <cstdint>
#include <chrono>
#include <iomanip>
#include <random>
#include <vector>
#include <algorithm>
#include <cmath>

using namespace bb6;

static int g_fail = 0;

static int sgn(int v) { return (v > 0) - (v < 0); }

struct Pos { uint64_t id, me, opp; };

static bool load_positions(const std::string& path, std::vector<Pos>& out) {
    std::ifstream in(path);
    if (!in) { std::cerr << "cannot open " << path << "\n"; return false; }
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::istringstream ss(line);
        Pos p;
        if (!(ss >> p.id >> p.me >> p.opp)) {
            std::cerr << "bad line: " << line << "\n"; return false;
        }
        out.push_back(p);
    }
    return true;
}

static bool gen_random_pos(uint64_t& me, uint64_t& opp,
                           int target_empties, std::mt19937& rng) {
    for (int attempt = 0; attempt < 2000; ++attempt) {
        int occupied = CELLS - target_empties;
        int me_cnt = occupied / 2;
        if (occupied > 2) {
            int wiggle = std::min(2, occupied / 2 - 1);
            int delta = static_cast<int>(rng() % (2 * wiggle + 1)) - wiggle;
            me_cnt += delta;
        }
        if (me_cnt < 1) me_cnt = 1;
        if (me_cnt >= occupied) me_cnt = occupied - 1;

        int cells[CELLS];
        for (int i = 0; i < CELLS; ++i) cells[i] = i;
        for (int i = CELLS - 1; i > 0; --i) {
            int j = static_cast<int>(rng() % (i + 1));
            std::swap(cells[i], cells[j]);
        }

        me = 0; opp = 0;
        for (int i = 0; i < me_cnt; ++i) me |= (1ULL << cells[i]);
        for (int i = me_cnt; i < occupied; ++i) opp |= (1ULL << cells[i]);

        if (bb6::gen_moves(me, opp) != 0) return true;
    }
    return false;
}

// ---- Mode 1: self-test ----------------------------------------------------
static int sym_tt_self_test() {
    std::mt19937 rng(42);
    solver::Solver S(22);
    S.set_sym_tt(true);
    S.set_use_tt(true);
    S.set_ordering(true);

    int emp = 12 + static_cast<int>(rng() % 9);
    uint64_t me0, opp0;
    if (!gen_random_pos(me0, opp0, emp, rng)) {
        std::cerr << "[FAIL] could not generate position\n";
        return 1;
    }
    emp = CELLS - popcount64(me0 | opp0);

    S.clear_tt();
    int val0 = S.solve_exact(me0, opp0);
    uint64_t nodes0 = S.nodes;
    std::cout << "[self-test] original: " << emp << " empties, value=" << val0
              << " nodes=" << nodes0 << "\n";

    int tested = 0;
    for (int t = 1; t < sym::N_SYMS; ++t) {
        auto [me_t, opp_t] = sym::apply_symmetry(me0, opp0, t);
        if (me_t == me0 && opp_t == opp0) {
            std::cout << "[self-test] variant t=" << t << " = original (skip)\n";
            continue;
        }
        ++tested;

        S.nodes = 0;
        int val_t = S.solve_exact(me_t, opp_t);
        uint64_t nodes_t = S.nodes;

        if (sgn(val_t) != sgn(val0)) {
            std::cerr << "[FAIL] variant t=" << t << " sign=" << sgn(val_t)
                      << " != original sign=" << sgn(val0) << "\n";
            ++g_fail;
        }
        if (nodes_t > nodes0 / 20) {
            std::cerr << "[FAIL] variant t=" << t << " nodes=" << nodes_t
                      << " > 5% of original " << nodes0 << "\n";
            ++g_fail;
        }
        std::cout << "[self-test] variant t=" << t << " value=" << val_t
                  << " nodes=" << nodes_t
                  << " (" << std::fixed << std::setprecision(1)
                  << (100.0 * nodes_t / nodes0) << "%)\n";
    }

    if (g_fail == 0 && tested > 0)
        std::cout << "[sym-tt-self-test] PASS (" << tested
                  << " variants, sign match + <=5% nodes)\n";
    else if (tested == 0)
        std::cout << "[sym-tt-self-test] SKIP (fully symmetric position)\n";
    else
        std::cerr << "[sym-tt-self-test] " << g_fail << " FAILURES\n";
    return g_fail == 0 ? 0 : 1;
}

// ---- Mode 2: bench --------------------------------------------------------
static int sym_tt_bench(int n_positions) {
    std::mt19937 rng(123);
    solver::Solver S(22);
    S.set_use_tt(true);
    S.set_ordering(true);

    struct Variant { uint64_t me, opp; };
    std::vector<Variant> all;

    for (int i = 0; i < n_positions; ++i) {
        int emp = 12 + static_cast<int>(rng() % 9);
        uint64_t me0, opp0;
        if (!gen_random_pos(me0, opp0, emp, rng)) {
            std::cerr << "[bench] gen failed at position " << i << "\n";
            return 2;
        }
        for (int t = 0; t < sym::N_SYMS; ++t) {
            auto [me_t, opp_t] = sym::apply_symmetry(me0, opp0, t);
            all.push_back({me_t, opp_t});
        }
    }

    int total = static_cast<int>(all.size());

    // Phase 1: sym_tt ON
    S.set_sym_tt(true);
    S.clear_tt();
    uint64_t nodes_on = 0;
    auto t0 = std::chrono::steady_clock::now();
    for (const auto& p : all) {
        S.solve_exact(p.me, p.opp);
        nodes_on += S.nodes;
    }
    auto t1 = std::chrono::steady_clock::now();
    double time_on = std::chrono::duration<double>(t1 - t0).count();

    // Phase 2: sym_tt OFF
    S.set_sym_tt(false);
    S.clear_tt();
    uint64_t nodes_off = 0;
    auto t2 = std::chrono::steady_clock::now();
    for (const auto& p : all) {
        S.solve_exact(p.me, p.opp);
        nodes_off += S.nodes;
    }
    auto t3 = std::chrono::steady_clock::now();
    double time_off = std::chrono::duration<double>(t3 - t2).count();

    S.set_sym_tt(true);

    std::cout << "sym-tt-bench: " << n_positions << " positions x " << sym::N_SYMS
              << " = " << total << " solves\n";
    std::cout << std::fixed << std::setprecision(4);
    std::cout << "  sym_tt ON : " << nodes_on << " nodes, " << time_on << " s, "
              << std::setprecision(0) << (time_on > 0 ? nodes_on / time_on : 0)
              << " nps\n";
    std::cout << std::setprecision(4);
    std::cout << "  sym_tt OFF: " << nodes_off << " nodes, " << time_off << " s, "
              << std::setprecision(0) << (time_off > 0 ? nodes_off / time_off : 0)
              << " nps\n";
    double saved = nodes_off > 0 ? 100.0 * (nodes_off - nodes_on) / nodes_off : 0.0;
    double speedup = time_off > 0 ? time_off / time_on : 0.0;
    std::cout << std::setprecision(1);
    std::cout << "  node reduction: " << saved << "%\n";
    std::cout << std::setprecision(2);
    std::cout << "  speedup: " << speedup << "x\n";

    return 0;
}

// ---- Mode 3: diff ---------------------------------------------------------
static int sym_tt_diff(const std::string& path) {
    std::vector<Pos> pos;
    if (!load_positions(path, pos)) return 2;

    solver::Solver S(22);
    S.set_sym_tt(true);
    S.set_use_tt(true);
    S.set_ordering(true);

    for (const Pos& p : pos) {
        S.clear_tt();
        int val = S.solve_exact(p.me, p.opp);
        uint64_t n = S.nodes;
        std::cout << p.id << " VALUE " << val << "\n";
        std::cout << "# " << p.id << " nodes=" << n << "\n";
    }
    return 0;
}

// ---- main ----------------------------------------------------------------
int main(int argc, char** argv) {
    std::string mode = argc >= 2 ? argv[1] : "";
    if (mode == "--sym-tt-self-test") {
        return sym_tt_self_test();
    }
    if (mode == "--sym-tt-bench" && argc >= 3) {
        int n = std::stoi(argv[2]);
        if (n < 1) { std::cerr << "N must be >= 1\n"; return 2; }
        return sym_tt_bench(n);
    }
    if (mode == "--sym-tt-diff" && argc >= 3) {
        return sym_tt_diff(argv[2]);
    }

    std::cerr << "usage:\n"
              << "  " << argv[0] << " --sym-tt-self-test\n"
              << "  " << argv[0] << " --sym-tt-bench N\n"
              << "  " << argv[0] << " --sym-tt-diff positions.txt\n";
    return 2;
}
