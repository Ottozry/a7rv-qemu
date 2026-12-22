#!/bin/sh
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
case "${1:-full}" in
  full) name=full; flags=-DR5_FULL ;;
  body) name=body; flags="-DR5_FULL -DR5_AREA_ONLY" ;;
  optics) name=optics; flags= ;;
  *) exit 2 ;;
esac
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -DR5_OSD -DR5_AREA $flags \
    -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 \
    -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now local.c "$libs/libdl-2.25.so" \
    "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o "out/osd-$name"
sha256sum "out/osd-$name"
