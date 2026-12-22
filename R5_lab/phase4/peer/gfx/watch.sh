#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
cc -Wall -Wextra -Wno-unused-parameter -Werror -O2 -shared -fPIC -fvisibility=hidden -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) gfx/dma_watch.c -o out/dma_watch.so $(pkg-config --libs glib-2.0)
sha256sum out/dma_watch.so
