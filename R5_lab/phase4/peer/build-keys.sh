#!/bin/sh
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
dest=out/power-gpio
flag=
if [ "${1:-}" = screen ]; then dest=out/power-screen; flag=-DR5_SCREEN; fi
if [ "${1:-}" = dial ]; then dest=out/power-dial; flag="-DR5_SCREEN -DR5_DIAL"; fi
if [ "${1:-}" = memory ]; then dest=out/power-memory; flag="-DR5_SCREEN -DR5_DIAL -DR5_RECALL"; fi
if [ "${1:-}" = vendor ]; then dest=out/power-vendor; flag="-DR5_SCREEN -DR5_DIAL -DR5_ORIGINAL_INIT"; fi
if [ "${1:-}" = vendor-memory ]; then dest=out/power-vendor-memory; flag="-DR5_SCREEN -DR5_DIAL -DR5_RECALL -DR5_ORIGINAL_INIT"; fi
aarch64-linux-gnu-gcc -DR5_BOARD_BUTTONS $flag -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now power.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o "$dest"
sha256sum "$dest"
