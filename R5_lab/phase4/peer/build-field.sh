#!/bin/sh
# An opt-in A/B experiment only. Never overwrite the regular desktop image.
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
for val in 0 1; do
  aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -DR5_OSD -DR5_FIELD_TEST="$val" \
    -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 \
    -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now local.c "$libs/libdl-2.25.so" \
    "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o "out/osd-field$val"
  sha256sum "out/osd-field$val"
done
