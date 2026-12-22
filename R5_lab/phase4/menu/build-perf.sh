#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p out
cc -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) perf.c -o out/perf.so $(pkg-config --libs glib-2.0)
sha256sum out/perf.so
