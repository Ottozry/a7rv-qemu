#!/bin/sh
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
cc -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) stalls.c -o out/stalls.so $(pkg-config --libs glib-2.0)
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now survey.c "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/survey
sha256sum out/stalls.so out/survey
