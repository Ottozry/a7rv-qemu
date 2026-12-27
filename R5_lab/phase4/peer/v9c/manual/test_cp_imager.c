/* Standalone observer-only test, runs without guest code or Qt/QEMU. */
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
typedef struct {
    union { uint8_t u8; uint16_t u16; uint32_t u32; uint64_t u64; } data;
} qemu_plugin_mem_value;
static unsigned task[] = {0x19d9784, 0, 0, 0};
static unsigned reads;
static FILE *out;
static unsigned stamp(void) { return 17; }
static int64_t g_get_monotonic_time(void) { return 42; }
static unsigned qemu_plugin_mem_is_store(unsigned mi) { return mi >> 2; }
static unsigned qemu_plugin_mem_size_shift(unsigned mi) { return mi & 3; }
static qemu_plugin_mem_value qemu_plugin_mem_get_value(unsigned mi) {
    qemu_plugin_mem_value v;
    (void)mi;
    v.data.u64 = UINT64_C(0x0123456789abcdef);
    ++reads;
    return v;
}
static void monitor(unsigned cpu, unsigned pc, uint64_t va, unsigned mi) {
#include "cp-imager.inc"
#include "cp-agc.inc"
#include "cp-lines.inc"
}
int main(void) {
    char line[200];
#ifdef _MSC_VER
    if (fopen_s(&out, "cp-imager-synthetic.tsv", "w+") != 0) return 1;
#else
    out = fopen("cp-imager-synthetic.tsv", "w+");
#endif
    assert(out);
    monitor(4, 0x3831cc, 0, 1);
    monitor(0, 0x3831d4, 0x100, 0);
    monitor(0, 0x1024, 0x1184bee, 2);
    monitor(4, 0x38363a, 0x102, 1);
    monitor(0, 0x38363e, 0x102, 1);
    monitor(0, 0x1313ac, 0x100, 1);
    assert(reads == 0);
    monitor(0, 0x3831cc, 0x100, 1);
    monitor(0, 0x38321e, 0x200, 1);
    monitor(0, 0x383280, 0x1184be8, 4);
    monitor(0, 0x55, 0x1184be6, 3);
    monitor(0, 0x3833ae, 0x1184b98, 4);
    monitor(0, 0x38363a, 0x102, 1);
    monitor(0, 0x383642, 0x2ca, 1);
    monitor(0, 0x38367e, 0x1184c48, 4);
    monitor(0, 0x13138e, 0x200, 2);
    monitor(0, 0x1313b4, 0x300, 5);
    assert(reads == 10);
    rewind(out);
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 3831cc 100 cdef 42 1 1 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 38321e 200 cdef 42 2 1 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_W 383280 1184be8 ef 42 3 0 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 55 1184be6 123456789abcdef 42 4 3 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_W 3833ae 1184b98 ef 42 5 0 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 38363a 102 cdef 42 6 1 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 383642 2ca cdef 42 7 1 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_W 38367e 1184c48 ef 42 8 0 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_R 13138e 200 89abcdef 42 9 2 1"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"imx_W 1313b4 300 cdef 42 10 1 2"));
    assert(!fgets(line,sizeof(line),out));
    fclose(out);
    puts("PASS IMX451 exposure and gain observer widths, region limits, access types, invalid CPU");
    return 0;
}
