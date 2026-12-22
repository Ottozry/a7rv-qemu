#!/bin/bash
# Run from the Windows project directory via WSL. Only the compiled pure-core test runs here.
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
sha256sum -c <<'SUM'
a51c9b297bdfda30aa6eadd80a5a6a97731fc590d08aae4f40eaf3fdb14b79be  virtual-hci.c
4a9bfd23ed064e00c7dd2e7196e38c2fafa14da41600ff64aa02437d08e9d74b  test-virtual-hci.c
3e6af7e1473799ffc970051a51fbb90bca5d96b0ce6189a83bccc4eb4e7965db  start-bt-virtual.sh
44b810ad806833aec8dcefb3579015ff8926c6403749fe76def260a198c357fd  LICENSE
SUM
mkdir -p out
gcc -std=gnu11 -Wall -Wextra -Werror -O2 test-virtual-hci.c -o out/test-core
timeout 6s ./out/test-core > out/test.txt
cat out/test.txt
for f in virtual-hci hci-check; do
    aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now "$f.c" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o "out/$f"
    aarch64-linux-gnu-readelf -h -l -d -V "out/$f" > "out/$f.elf.txt"
    grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' "out/$f.elf.txt"
done
sha256sum out/virtual-hci out/hci-check > out/build.sha256
