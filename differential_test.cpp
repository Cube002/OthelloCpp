// differential_test.cpp
// ---------------------------------------------------------------------------
// Test driver for the 6x6 bitboard core. Two modes:
//
//   ./bbtest --selftest
//       A handful of hardcoded invariants (initial-position move list, a known
//       flip, terminal/full board, a forced-pass position). Catches gross bugs
//       before the Python diff. Exits non-zero on any failure.
//
//   ./bbtest --diff positions.txt > cpp_answers.txt
//       Reads positions (one per line: "id me opp", me/opp decimal uint64,
//       mover's frame) and emits, per position, answer lines tagged by the
//       operation under test so a mismatch localises the broken primitive:
//
//         <id> MOVES <a0 a1 ...>|PASS
//         <id> TERMINAL <0|1>
//         <id> COUNT <count(me)> <count(opp)>
//         <id> APPLY <action> <me'> <opp'>      (one per legal placing move,
//                                                 ascending; mover's frame)
//
//   The Python oracle (differential.py oracle) emits byte-identical lines for
//   the SAME positions.txt using the array-based OthelloEnv. `diff` the two.
// ---------------------------------------------------------------------------
#include "bitboard6.hpp"

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <cstdint>
#include <cstdlib>

using namespace bb6;

// ---------------------------- self-tests -----------------------------------
static int g_fail = 0;

static void check(bool ok, const std::string& what) {
    if (!ok) { std::cerr << "[FAIL] " << what << "\n"; ++g_fail; }
}

template <class T>
static void check_eq(const T& got, const T& exp, const std::string& what) {
    if (!(got == exp)) {
        std::cerr << "[FAIL] " << what << "  got=" << got << " exp=" << exp << "\n";
        ++g_fail;
    }
}

static std::string moves_str(uint64_t me, uint64_t opp) {
    std::ostringstream os;
    auto v = legal_actions(me, opp);
    for (size_t i = 0; i < v.size(); ++i) { if (i) os << ' '; os << v[i]; }
    return os.str();
}

static void selftest() {
    // Initial 6x6 position (OthelloEnv.reset, N=6): mid1=2, mid2=3.
    //   me (X) = (2,2),(3,3) = bits 14,21 ;  opp (O) = (2,3),(3,2) = bits 15,20
    const uint64_t me0  = cell_bit(2,2) | cell_bit(3,3);
    const uint64_t opp0 = cell_bit(2,3) | cell_bit(3,2);

    // Four classic opening moves: (1,3)=9, (2,4)=16, (3,1)=19, (4,2)=26.
    check_eq(moves_str(me0, opp0), std::string("9 16 19 26"),
             "initial legal moves");
    check(!is_terminal(me0, opp0), "initial not terminal");
    check_eq(count(me0), 2, "initial me count");
    check_eq(count(opp0), 2, "initial opp count");

    // Play (2,4)=16: brackets O at (2,3) using X at (2,2) (direction W).
    // Result: me gains 16 and flips 15; opp loses 15, keeps 20.
    uint64_t m1, o1;
    apply_move_cell(me0, opp0, 16, m1, o1);
    check_eq(m1, uint64_t(me0 | cell_bit(2,4) | cell_bit(2,3)), "apply(16) me'");
    check_eq(o1, uint64_t(cell_bit(3,2)),                       "apply(16) opp'");
    check_eq(count(m1), 4, "apply(16) me count");
    check_eq(count(o1), 1, "apply(16) opp count");

    // Full board, all mine: nobody can move -> terminal.
    check(is_terminal(FULL, 0ULL), "full board terminal");
    check_eq(count(FULL), 36, "full board count");

    // Forced-pass position: me at (0,1)=bit1, opp at (0,0)=bit0.
    //   me cannot move (col-0 edge guard blocks the only ray) -> legal == {PASS}
    //   opp CAN move (place at (0,2), bracketing me) -> NOT terminal.
    const uint64_t meP  = cell_bit(0,1);
    const uint64_t oppP = cell_bit(0,0);
    check_eq(moves_str(meP, oppP), std::string("36"), "forced pass: only PASS");
    check(gen_moves(oppP, meP) != 0, "forced pass: opponent has a move");
    check(!is_terminal(meP, oppP), "forced pass: not terminal");

    // Edge-guard sanity: a corner disc cannot wrap. Single me at (0,5)=bit5,
    // opp empty -> no legal moves (and no spurious wrap into row 1).
    check_eq(gen_moves(cell_bit(0,5), 0ULL), uint64_t(0), "corner no-wrap");

    if (g_fail == 0) std::cout << "[selftest] all checks passed\n";
    else             std::cerr << "[selftest] " << g_fail << " FAILURES\n";
}

// ---------------------------- diff mode ------------------------------------
static void emit_position(uint64_t id, uint64_t me, uint64_t opp) {
    // MOVES
    std::cout << id << " MOVES";
    uint64_t mv = gen_moves(me, opp);
    if (mv == 0) {
        std::cout << " PASS\n";
    } else {
        auto acts = legal_actions(me, opp);    // ascending
        for (int a : acts) std::cout << ' ' << a;
        std::cout << '\n';
    }
    // TERMINAL
    std::cout << id << " TERMINAL " << (is_terminal(me, opp) ? 1 : 0) << '\n';
    // COUNT
    std::cout << id << " COUNT " << count(me) << ' ' << count(opp) << '\n';
    // APPLY (placing moves only, ascending)
    uint64_t m = mv;
    while (m) {
        int a = ctz64(m);
        m &= m - 1;
        uint64_t me2, opp2;
        apply_move_cell(me, opp, a, me2, opp2);
        std::cout << id << " APPLY " << a << ' ' << me2 << ' ' << opp2 << '\n';
    }
}

static int diff_mode(const std::string& path) {
    std::ifstream in(path);
    if (!in) { std::cerr << "cannot open " << path << "\n"; return 2; }
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::istringstream ss(line);
        uint64_t id, me, opp;
        if (!(ss >> id >> me >> opp)) {
            std::cerr << "bad line: " << line << "\n";
            return 2;
        }
        emit_position(id, me, opp);
    }
    return 0;
}

int main(int argc, char** argv) {
    if (argc >= 2 && std::string(argv[1]) == "--selftest") {
        selftest();
        return g_fail == 0 ? 0 : 1;
    }
    if (argc >= 3 && std::string(argv[1]) == "--diff") {
        return diff_mode(argv[2]);
    }
    std::cerr << "usage:\n"
              << "  " << argv[0] << " --selftest\n"
              << "  " << argv[0] << " --diff positions.txt > cpp_answers.txt\n";
    return 2;
}
