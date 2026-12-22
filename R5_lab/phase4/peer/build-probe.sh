#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -s out/events.h
cc -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) queues.c -o out/queues.so $(pkg-config --libs glib-2.0)
sha256sum out/queues.so
