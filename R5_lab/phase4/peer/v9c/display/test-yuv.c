/* SPDX-License-Identifier: GPL-2.0-or-later
 * Host-side log formatter fixture. Does not load the guest or QEMU.
 * cl /std:c11 /W4 /WX /TC test-yuv.c
 */
#include <assert.h>
#include <stdbool.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
typedef struct {
    union {uint8_t u8; uint16_t u16; uint32_t u32; uint64_t u64;} data;
} qemu_plugin_mem_value;
static unsigned stamp(void) { return 99; }
static int64_t g_get_monotonic_time(void) { return INT64_C(1000001); }
static unsigned qemu_plugin_mem_size_shift(unsigned mi) { return mi & 3; }
static bool qemu_plugin_mem_is_store(unsigned mi) { return (mi & 4) != 0; }
static qemu_plugin_mem_value qemu_plugin_mem_get_value(unsigned mi)
{
    qemu_plugin_mem_value v;
    switch (mi & 3) {
    case 0: v.data.u8 = 7; break;
    case 1: v.data.u16 = 0x7001; break;
    case 2: v.data.u32 = 0xfe1ef000; break;
    default: v.data.u64 = UINT64_C(0x3fe1ef000); break;
    }
    return v;
}
static void observe(FILE *out, unsigned pc, uint64_t va, unsigned mi)
{
    unsigned cpu = 1;
    unsigned task[] = {0, 0x19d7aa4};
#include "cp-yuv.inc"
#include "cp-tv.inc"
#include "cp-vdf.inc"
}
int main(void)
{
    FILE *out = NULL;
#ifdef _MSC_VER
    assert(!fopen_s(&out, "yuv-fixture.tmp", "w+bxD"));
#else
    out = tmpfile();
#endif
    assert(out);
    observe(out, 0x5460c8, 0x1667788, 2);
    observe(out, 0x1f5fdb, 0x11, 0);
    observe(out, 0x1f5fda, 0x12, 0);
    observe(out, 0x5509e2, 0x14, 5);
    observe(out, 0x5460c8, 0x1667784, 2);
    observe(out, 0x5268ba, 0x40, 3);
    observe(out, 0x6212e0, 0x169fe6e, 0);
    observe(out, 0x6212e6, 0x169fe54, 1);
    observe(out, 0x6212ce, 0x169fe58, 2);
    observe(out, 0x62132c, 0x169fe6f, 0);
    observe(out, 0x61b738, 0x16a0bbe, 0);
    observe(out, 0x61b73e, 0x16a0bb4, 1);
    observe(out, 0x1, 0x16a0bb4, 6);
    observe(out, 0x2, 0x16a04d4, 5);
    observe(out, 0x3, 0x16a0e34, 5);
    observe(out, 0x4, 0x169fe54, 7);
    observe(out, 0x5, 0x16a03d4, 7);
    observe(out, 0x6, 0x16a0d34, 7);
    observe(out, 0x7, 0x16a0bb4, 0);
    observe(out, 0x6b5f46, 0x11d9b43, 0);
    observe(out, 0x6b5f50, 0x11d9b43, 4);
    observe(out, 0x1f9062, 0xce3864, 2); /* unrelated TCB */
    observe(out, 0x1f74d4, 0x200886a4, 2);
    rewind(out);
    const char *expected[] = {
        "99 1 19d7aa4 yuv 1f5fda 12 7 1000001 1 1 R\n",
        "99 1 19d7aa4 yuv 5509e2 14 7001 1000001 1 2 W\n",
        "99 1 19d7aa4 yuv 5460c8 1667784 fe1ef000 1000001 1 4 R\n",
        "99 1 19d7aa4 yuv 5268ba 40 3fe1ef000 1000001 1 8 R\n",
        "99 1 19d7aa4 view 6212e0 169fe6e 7 1000001 1 1 R\n",
        "99 1 19d7aa4 view 6212e6 169fe54 7001 1000001 1 2 R\n",
        "99 1 19d7aa4 view 6212ce 169fe58 fe1ef000 1000001 1 4 R\n",
        "99 1 19d7aa4 view 62132c 169fe6f 7 1000001 1 1 R\n",
        "99 1 19d7aa4 view 61b738 16a0bbe 7 1000001 1 1 R\n",
        "99 1 19d7aa4 view 61b73e 16a0bb4 7001 1000001 1 2 R\n",
        "99 1 19d7aa4 view 1 16a0bb4 fe1ef000 1000001 1 4 W\n",
        "99 1 19d7aa4 view 2 16a04d4 7001 1000001 1 2 W\n",
        "99 1 19d7aa4 view 3 16a0e34 7001 1000001 1 2 W\n",
        "99 1 19d7aa4 view 4 169fe54 3fe1ef000 1000001 1 8 W\n",
        "99 1 19d7aa4 vdf 6b5f46 11d9b43 7 1000001 1 1 R\n",
        "99 1 19d7aa4 vdf 6b5f50 11d9b43 7 1000001 1 1 W\n",
        "99 1 19d7aa4 vdf 1f74d4 200886a4 fe1ef000 1000001 1 4 R\n"
    };
    char line[160];
    for (size_t i = 0; i < sizeof(expected) / sizeof(expected[0]); ++i) {
        assert(fgets(line, sizeof(line), out));
        assert(!strcmp(line, expected[i]));
    }
    assert(!fgets(line, sizeof(line), out));
    fclose(out);
    puts("PASS YUV observer widths 1/2/4/8, direction, PC and semaphore filters");
    puts("PASS Tv/Av slot ranges, cursors, writes and all six read sites");
    puts("PASS VDF arm/read, record type and task filter");
}
