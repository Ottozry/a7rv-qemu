#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
cc -std=gnu11 -Wall -Wextra -Werror -O3 -fPIC -shared v8/pixels.c -o out/pixels8.next -lm
mv out/pixels8.next out/pixels8.so
libs=../../../固件解包_A7R5_4.00/fs/nflasha7/lib
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -static v8/sd8.c -o out/sd8
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIC -shared -nostdlib -fno-stack-protector -Wl,-z,defs,-z,relro,-z,now v8/card.c "$libs/libdl-2.25.so" "$libs/libpthread-2.25.so" "$libs/libc-2.25.so" "$libs/ld-2.25.so" -lgcc -o out/card8.so
python3 -B v8/pack.py
cc -std=gnu11 -Wall -Wextra -Werror -O2 -shared -fPIC -fvisibility=hidden -DR5_LIVE -DR5_CARD -Iv6 -Iv8 \
    -I/opt/r5/qemu-11.1.2/include/plugins $(pkg-config --cflags glib-2.0) \
    device/dial-observer.c -o out/sd-observer.next $(pkg-config --libs glib-2.0)
mv out/sd-observer.next out/sd-observer.so
