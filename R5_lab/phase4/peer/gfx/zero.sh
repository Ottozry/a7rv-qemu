#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
name=zero
source=gfx/zero.c
opt=
if [ "$#" -gt 0 ]; then
    case "$1" in
        cache) name=cache; opt=-DR5_CACHE ;;
        dispatch) name=dispatch; opt=-DR5_AV_PERF; source=../menu/perf.c ;;
        *) exit 2 ;;
    esac
fi
cc $opt -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden \
    -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) "$source" \
    -o "out/$name.so" $(pkg-config --libs glib-2.0)
sha256sum "out/$name.so"
