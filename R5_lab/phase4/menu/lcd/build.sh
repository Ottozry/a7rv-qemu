#!/bin/bash
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
libs='../../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
mkdir -p out
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now panel-check.c "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/panel-check
aarch64-linux-gnu-readelf -h -l -d -V out/panel-check > out/panel-check.elf.txt
grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' out/panel-check.elf.txt
sha256sum out/panel-check > out/panel-check.sha256
