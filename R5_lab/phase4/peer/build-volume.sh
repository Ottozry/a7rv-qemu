#!/bin/sh
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
dest=out/volume
flag=
if [ "${1:-}" = vendor ]; then dest=out/volume-vendor; flag=-DR5_ORIGINAL_INIT; fi
aarch64-linux-gnu-gcc $flag -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now volume.c "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o "$dest"
sha256sum "$dest"
