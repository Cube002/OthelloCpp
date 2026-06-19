// solver_test.cpp
// ---------------------------------------------------------------------------
// Driver for the 6x6 solver (plan §10 step 2). Modes:
//
//   ./solver_test --selftest
//       Hardcoded tiny endgames (0-1 empties) whose value is obvious by hand,
//       plus the cheap C++ invariants on those positions:
//         WLD-sign == EXACT-sign , value(TT on) == value(TT off).
//       Exits non-zero on any failure.
//
//   ./solver_test --diff positions.txt > cpp_values.txt
//       For each "id me opp" line, emit  "<id> VALUE <margin>"  using the
//       EXACT solver (TT on). This is byte-identical in format to the Python
//       oracle (differential.py solveoracle) for the SAME file -> diff them.
//       ALSO runs the C++ invariants (b) on EVERY position:
//         value(TT on) == value(TT off)   and   sign(WLD) == sign(EXACT)
//       and exits non-zero (with a stderr report) if any position violates
//       them, so a single run covers acceptance bars (a) and (b).
//
//   ./solver_test --sweep positions.txt [repeats]
//       Measure-first (§8). For each position: clear TT, EXACT-solve (TT on),
//       print  id  empties  nodes  time_s  nodes_per_s  wld_nodes wld_s
//       margin (W/L/D).
//       Optional `repeats` (default 1): solve each position `repeats` times,
//       each from a COLD transposition table, and report the MINIMUM wall time
//       over the repeats. Node counts are deterministic (cold TT every run), so
//       only the timing varies; taking the min strips scheduler/cache noise and
//       gives the cleanest per-position cost estimate. This matters because the
//       deep positions are few and a single cold solve there is timing-noisy,
//       and the downstream E_exact decision is a worst-case-TIME threshold.
//       repeats=1 reproduces the original step-2 behaviour byte-for-byte, so
//       run_solver.sh (which calls `--sweep file` with no repeat arg) is
//       unaffected.
// ---------------------------------------------------------------------------
#include "solver.hpp"

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <cstdint>
#include <chrono>
#include <iomanip>
#include <cstdlib>
#include <algorithm>

using namespace bb6;

static int g_fail = 0;
static void check_eq(long long got, long long exp, const std::string& what) {
    if (got != exp) {
        std::cerr << "[FAIL] " << what << "  got=" << got << " exp=" << exp << "\n";
        ++g_fail;
    }
}
static int sgn(int v) { return (v > 0) - (v < 0); }

// Solve a position three ways and assert the cross-mode invariants.
static void check_invariants(solver::Solver& S, uint64_t me, uint64_t opp,
                             const std::string& tag) {
    S.set_use_tt(true);  S.set_ordering(true);  S.clear_tt();
    int ex_on = S.solve_exact(me, opp);
    S.set_use_tt(false); S.clear_tt();
    int ex_off = S.solve_exact(me, opp);
    S.set_use_tt(true);  S.clear_tt();
    int wld = S.solve_wld(me, opp);
    if (ex_on != ex_off)
        check_eq(ex_on, ex_off, tag + ": TT-on==TT-off");
    if (sgn(wld) != sgn(ex_on))
        check_eq(sgn(wld), sgn(ex_on), tag + ": sign(WLD)==sign(EXACT)");
}

static void selftest() {
    solver::Solver S(20);  // small TT is plenty for tiny endgames

    // --- 0 empties: full boards are terminal; value == disc margin ----------
    // all me -> +36
    check_eq(S.solve_exact(FULL, 0ULL), 36, "full all-me margin");
    // all opp -> -36
    check_eq(S.solve_exact(0ULL, FULL), -36, "full all-opp margin");
    // 20-16 split full board -> +4 (sign = win). me = cells 0..19, opp 20..35.
    {
        uint64_t me = 0, opp = 0;
        for (int c = 0; c < 20; ++c) me |= (1ULL << c);
        for (int c = 20; c < 36; ++c) opp |= (1ULL << c);
        check_eq(S.solve_exact(me, opp), 4, "full 20-16 margin");
        check_eq(sgn(S.solve_wld(me, opp)), 1, "full 20-16 WLD sign");
    }
    // 18-18 split full board -> draw (0).
    {
        uint64_t me = 0, opp = 0;
        for (int c = 0; c < 18; ++c) me |= (1ULL << c);
        for (int c = 18; c < 36; ++c) opp |= (1ULL << c);
        check_eq(S.solve_exact(me, opp), 0, "full 18-18 draw");
        check_eq(sgn(S.solve_wld(me, opp)), 0, "full 18-18 WLD sign");
    }

    // --- 1 empty, side-to-move plays the last move and sweeps --------------
    // Only empty cell = 35. Row5: 30=me, 31..34=opp; cells 0..29 = me.
    // me plays 35 (dir W brackets 31..34 against me@30) -> me=36, opp=0.
    // Game-theoretic margin for the mover = +36.
    {
        uint64_t me = 0, opp = 0;
        for (int c = 0; c < 30; ++c) me |= (1ULL << c);  // 0..29
        me |= (1ULL << 30);                              // (5,0)
        for (int c = 31; c <= 34; ++c) opp |= (1ULL << c);
        // empty = 35
        check_eq(count(me), 31, "endgame#1 me count");
        check_eq(count(opp), 4, "endgame#1 opp count");
        check_eq(S.solve_exact(me, opp), 36, "endgame#1 mover sweeps +36");
        check_eq(sgn(S.solve_wld(me, opp)), 1, "endgame#1 WLD sign");
    }

    // --- 1 empty, mover is FORCED TO PASS, opponent sweeps ------------------
    // Only empty cell = 35. cells 0..29 = opp, 30 = opp, 31..34 = me.
    // mover (me) has no move at 35 (W neighbour 34 is me, no bracket); opp can
    // play 35 (W brackets 31..34 against opp@30). After pass+opp move:
    // opp=36, me=0 -> margin for original mover = -36.
    {
        uint64_t me = 0, opp = 0;
        for (int c = 0; c < 30; ++c) opp |= (1ULL << c);  // 0..29
        opp |= (1ULL << 30);                              // (5,0)
        for (int c = 31; c <= 34; ++c) me |= (1ULL << c);
        check_eq(count(me), 4, "endgame#2 me count");
        check_eq(count(opp), 31, "endgame#2 opp count");
        // sanity: mover has no placing move, opponent does -> forced pass.
        check_eq(gen_moves(me, opp) == 0 ? 1 : 0, 1, "endgame#2 mover must pass");
        check_eq(gen_moves(opp, me) != 0 ? 1 : 0, 1, "endgame#2 opp has move");
        check_eq(S.solve_exact(me, opp), -36, "endgame#2 forced-pass -> -36");
        check_eq(sgn(S.solve_wld(me, opp)), -1, "endgame#2 WLD sign");
    }

    // --- cross-mode invariants on a handful of small reachable positions ----
    check_invariants(S, FULL, 0ULL, "inv full-me");
    {
        uint64_t me = 0, opp = 0;
        for (int c = 0; c < 30; ++c) me |= (1ULL << c);
        me |= (1ULL << 30);
        for (int c = 31; c <= 34; ++c) opp |= (1ULL << c);
        check_invariants(S, me, opp, "inv endgame#1");
    }

    if (g_fail == 0) std::cout << "[selftest] all checks passed\n";
    else             std::cerr << "[selftest] " << g_fail << " FAILURES\n";
}

// Read "id me opp" lines (decimal uint64, mover's frame). Skip #/empty lines.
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

static int diff_mode(const std::string& path) {
    std::vector<Pos> pos;
    if (!load_positions(path, pos)) return 2;

    solver::Solver S(22);
    int inv_fail = 0;

    for (const Pos& p : pos) {
        // EXACT margin (TT on) -> the line we diff against the oracle.
        S.set_use_tt(true);  S.set_ordering(true);  S.clear_tt();
        int ex_on = S.solve_exact(p.me, p.opp);
        std::cout << p.id << " VALUE " << ex_on << "\n";

        // Invariant (b): TT-off must match, and WLD sign must match.
        S.set_use_tt(false); S.clear_tt();
        int ex_off = S.solve_exact(p.me, p.opp);
        S.set_use_tt(true);  S.clear_tt();
        int wld = S.solve_wld(p.me, p.opp);

        if (ex_on != ex_off) {
            std::cerr << "[INV-FAIL] id=" << p.id << " TT-on=" << ex_on
                      << " TT-off=" << ex_off << "\n";
            ++inv_fail;
        }
        if (sgn(wld) != sgn(ex_on)) {
            std::cerr << "[INV-FAIL] id=" << p.id << " sign(WLD)=" << sgn(wld)
                      << " sign(EXACT)=" << sgn(ex_on) << "\n";
            ++inv_fail;
        }
    }
    if (inv_fail == 0)
        std::cerr << "[invariants] all " << pos.size()
                  << " positions: TT-on==TT-off and sign(WLD)==sign(EXACT)\n";
    else
        std::cerr << "[invariants] " << inv_fail << " FAILURES\n";
    return inv_fail == 0 ? 0 : 1;
}

static int sweep_mode(const std::string& path, int repeats) {
    std::vector<Pos> pos;
    if (!load_positions(path, pos)) return 2;
    if (repeats < 1) repeats = 1;

    solver::Solver S(22);
    S.set_use_tt(true);
    S.set_ordering(true);

    std::cout << std::left
              << std::setw(6)  << "id"
              << std::setw(9)  << "empties"
              << std::setw(15) << "exact_nodes"
              << std::setw(11) << "exact_s"
              << std::setw(15) << "exact_nps"
              << std::setw(14) << "wld_nodes"
              << std::setw(11) << "wld_s"
              << std::setw(9)  << "margin"
              << "WLD\n";

    for (const Pos& p : pos) {
        int emp = CELLS - popcount64(p.me | p.opp);

        // EXACT: `repeats` cold-TT solves; keep the MIN wall time. Nodes are
        // identical every run (cold TT -> deterministic), so we just keep them.
        int v = 0;
        uint64_t exact_nodes = 0;
        double dt = 0.0;
        for (int r = 0; r < repeats; ++r) {
            S.clear_tt();
            auto t0 = std::chrono::steady_clock::now();
            v = S.solve_exact(p.me, p.opp);
            auto t1 = std::chrono::steady_clock::now();
            double d = std::chrono::duration<double>(t1 - t0).count();
            if (r == 0 || d < dt) dt = d;
            exact_nodes = S.nodes;
        }
        double nps = dt > 0 ? exact_nodes / dt : 0.0;

        // WLD: same protocol, independent of the exact timing above.
        uint64_t wld_nodes = 0;
        double wdt = 0.0;
        for (int r = 0; r < repeats; ++r) {
            S.clear_tt();
            auto w0 = std::chrono::steady_clock::now();
            S.solve_wld(p.me, p.opp);
            auto w1 = std::chrono::steady_clock::now();
            double d = std::chrono::duration<double>(w1 - w0).count();
            if (r == 0 || d < wdt) wdt = d;
            wld_nodes = S.nodes;
        }

        const char* wld = v > 0 ? "WIN" : (v < 0 ? "LOSS" : "DRAW");
        std::cout << std::left
                  << std::setw(6)  << p.id
                  << std::setw(9)  << emp
                  << std::setw(15) << exact_nodes
                  << std::setw(11) << std::fixed << std::setprecision(4) << dt
                  << std::setw(15) << std::fixed << std::setprecision(0) << nps
                  << std::setw(14) << wld_nodes
                  << std::setw(11) << std::fixed << std::setprecision(4) << wdt
                  << std::setw(9)  << v
                  << wld << "\n";
    }
    return 0;
}

int main(int argc, char** argv) {
    std::string mode = argc >= 2 ? argv[1] : "";
    if (mode == "--selftest") {
        selftest();
        return g_fail == 0 ? 0 : 1;
    }
    if (mode == "--diff" && argc >= 3) return diff_mode(argv[2]);
    if (mode == "--sweep" && argc >= 3) {
        int repeats = (argc >= 4) ? std::atoi(argv[3]) : 1;
        return sweep_mode(argv[2], repeats);
    }

    std::cerr << "usage:\n"
              << "  " << argv[0] << " --selftest\n"
              << "  " << argv[0] << " --diff positions.txt  > cpp_values.txt\n"
              << "  " << argv[0] << " --sweep positions.txt [repeats]\n";
    return 2;
}
