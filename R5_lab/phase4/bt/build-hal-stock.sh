#!/bin/bash
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
app='../../../固件解包_A7R5_4.00/fs/nflasha15/lib'
sha256sum -c <<SUM
0d0be8f1e48b3c74330f9afab698ac352b3c2a922f7231ffc836591529a9fdf9  $app/libObj.so
86416c4fc2fc3385ac66efa8543fa6190234544ab74d1231ffbcdd8333c5f027  $app/libhardware.so
867d49bb929773c64d831f4c1b342a29ef210cee426f9b1aba23ef938f7b5b55  $app/libInfraBluetoothCore.so
cd5854a4fce37e4186c36c7cb5b1d5b0ca50e75813dde7f74b746c87c4e67d81  $app/libbluetoothdefault.so
SUM
mkdir -p out
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now hal-stock.c "$libs/libdl-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/hal-stock
aarch64-linux-gnu-readelf -h -l -d -V out/hal-stock > out/hal-stock.elf.txt
grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' out/hal-stock.elf.txt
sha256sum out/hal-stock > out/hal-stock.sha256
