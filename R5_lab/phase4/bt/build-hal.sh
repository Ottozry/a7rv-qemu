#!/bin/bash
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now hal-check.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/hal-check
aarch64-linux-gnu-readelf -h -l -d -V out/hal-check > out/hal-check.elf.txt
grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' out/hal-check.elf.txt
sha256sum out/hal-check > out/hal-check.sha256
