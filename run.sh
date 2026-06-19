#!/usr/bin/env bash
# Build + verify the 6x6 bitboard core in WSL2 (g++).
# Usage: ./run.sh
set -euo pipefail

# 1. build
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic differential_test.cpp -o bbtest

# 2. C++-only self-tests (fast sanity; exits non-zero on failure)
./bbtest --selftest

# 3. differential test vs the array-based Python oracle (environment.py)
python3 differential.py gen --out positions.txt --playouts 2000 --random 3000 --seed 0
python3 differential.py oracle --in positions.txt > py_answers.txt
./bbtest --diff positions.txt > cpp_answers.txt

# 4. compare — empty diff == pass
if diff -q py_answers.txt cpp_answers.txt >/dev/null; then
    echo "DIFFERENTIAL TEST: PASS  ($(wc -l < positions.txt) positions, $(wc -l < py_answers.txt) checks)"
else
    echo "DIFFERENTIAL TEST: MISMATCH — inspect:"
    diff py_answers.txt cpp_answers.txt | head -40
    exit 1
fi
