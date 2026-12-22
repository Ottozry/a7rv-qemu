#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p out
for name in gfx/test gfx/unit gfx/test-screen device/test-osd device/test-axis device/test-dial device/test-adc device/test device/test-imager device/test-record pcie/test-clock pcie/test-ddrc pcie/test-usb device/test-remote; do
    path="out/check-${name%/*}-${name##*/}"
    cc -std=gnu11 -Wall -Wextra -Werror -g -O1 -I../menu -fsanitize=address,undefined -fno-sanitize-recover=all "$name.c" -o "$path"
    "$path"
    printf 'PASS %s\n' "$name"
done
