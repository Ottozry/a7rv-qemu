#!/bin/sh
set -eu
cd "$(dirname "$0")"/..
cc -std=gnu11 -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden -DR5_LIVE -Iv6 \
   -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) \
   device/dial-observer.c -o out/cp-observer.$$.so $(pkg-config --libs glib-2.0)
mv -f out/cp-observer.$$.so out/cp-observer.so
sha256sum out/cp-observer.so
