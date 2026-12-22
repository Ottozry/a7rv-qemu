#!/bin/sh
set -eu
ulimit -c 0
cd "$(dirname "$0")"
for name in compact panel lcd clock; do
    grep -q '^END ' "runs/$name/gpe.log" || { echo "Need complete $name recording"; exit 2; }
done
cc -std=c11 -Wall -Wextra -Werror -O2 test_engine.c -o out/test-engine
./out/test-engine runs/compact/gpe.log runs/panel/gpe.log runs/lcd/gpe.log runs/clock/gpe.log
