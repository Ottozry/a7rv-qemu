#!/bin/sh
set -eu
cd "$(dirname "$0")"
cc -Wall -Wextra -Werror -O2 -DR5_LOOP -DR5_SENSOR_TRACE -shared -fPIC -fvisibility=hidden \
    -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) stalls.c \
    -o out/frame-observer.so $(pkg-config --libs glib-2.0)
sha256sum out/frame-observer.so
