#!/bin/sh
set -eu
cd "$(dirname "$0")"
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
app='../../../固件解包_A7R5_4.00/fs/nflasha15/lib'
printf '09ebf5980237fc473077dc844763dcb00cba423f431646e3be7c0ca49ea70ff3  %s\n' "$app/libosal_uipc.so" | sha256sum -c -
mkdir -p out
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now peer.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/peer
aarch64-linux-gnu-readelf -h -l -d -V out/peer > out/peer.elf.txt
grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' out/peer.elf.txt
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now power.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/power
aarch64-linux-gnu-gcc -DR5_EACH -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now peer.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/each
sha256sum out/peer out/power out/each
