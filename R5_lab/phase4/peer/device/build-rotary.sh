#!/bin/sh
set -eu
cd "$(dirname "$0")"/..
mkdir -p out
cc -std=gnu11 -Wall -Wextra -Werror -O2 -fsanitize=undefined device/test-rotary.c -ldl -o out/test-rotary
./out/test-rotary
cc -std=gnu11 -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden \
   -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) \
   device/dial-observer.c -o out/dial-observer.so $(pkg-config --libs glib-2.0)
sha256sum out/dial-observer.so
