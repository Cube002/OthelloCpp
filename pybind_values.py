#!/usr/bin/env python3
"""pybind_values.py
================================================================================
Value emitter that mirrors ``solver_test --diff`` but goes THROUGH the Python
import surface (``solver_backend``). For each ``id me opp`` corpus line it prints

    <id> VALUE <margin>

byte-identical in format to ``differential.py solveoracle``, so the two outputs
can be ``diff``-ed directly (empty == PASS).

It is backend-agnostic on purpose:
  * with the C++ backend it validates the pybind11 binding end-to-end -- the
    uint64 masks must survive the FFI round-trip and the margins must match the
    independent oracle (run_bindings.sh bar (b));
  * with ``OTHELLO_FORCE_PYTHON=1`` it instead validates the pure-Python
    fallback against the same oracle (bar (d)).

Margins use a fresh ``Solver`` with TT on and the TT cleared per position,
matching ``solver_test --diff`` exactly (the C++ solver guarantees
value(TT on) == value(TT off), so this is purely belt-and-braces for byte
identity and determinism).
"""
import argparse
import sys

import solver_backend as sb


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="infile", required=True,
                    help="corpus file of 'id me opp' lines (mover's frame)")
    args = ap.parse_args()

    S = sb.Solver(22)        # one reusable solver
    S.set_use_tt(True)       # TT on (no-op on the fallback, which keeps it off)
    S.set_ordering(True)

    out = sys.stdout
    with open(args.infile) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pid_s, me_s, opp_s = line.split()
            pid, me, opp = int(pid_s), int(me_s), int(opp_s)
            S.clear_tt()                       # fresh TT per position, like --diff
            margin = S.solve_exact(me, opp)
            out.write(f"{pid} VALUE {margin}\n")


if __name__ == "__main__":
    main()
