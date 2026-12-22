#!/bin/bash
set -eu
cd "$(dirname "$0")"
export LC_ALL=C
libs='../../../固件解包_A7R5_4.00/fs/nflasha7/lib'
echo 'a51c9b297bdfda30aa6eadd80a5a6a97731fc590d08aae4f40eaf3fdb14b79be  virtual-hci.c' | sha256sum -c -
mkdir -p out
gcc -std=gnu11 -Wall -Wextra -Werror -O2 test-rome.c -o out/test-rome
timeout 6s ./out/test-rome > out/test-rome.txt
cat out/test-rome.txt
# Only the diagnostic logging callback acquires a label. No additional events.
python3 - <<'PY'
from pathlib import Path
src=Path('virtual-hci.c').read_text()
point='    hexlog("params",p,n); hexlog("event",e,en);'
assert src.count(point)==1
tag='    if (op==0xfc00) fprintf(stderr," rome_version_req=%d plen=%zu",is_rome_version(op,p,n),n);'
Path('out/virtual-rome.c').write_text(src.replace('static void guest_log(', '#include "../rome-observer.h"\nstatic void guest_log(',1).replace(point,tag+'\n'+point))
PY
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now out/virtual-rome.c "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/virtual-rome
aarch64-linux-gnu-readelf -h -l -d -V out/virtual-rome > out/virtual-rome.elf.txt
grep -E 'Machine:|interpreter:|NEEDED|Name: GLIBC_' out/virtual-rome.elf.txt
sha256sum out/virtual-rome > out/virtual-rome.sha256
