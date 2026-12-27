/* SPDX-License-Identifier: GPL-2.0-or-later
 * Offline synthetic trace test. No devices or guest code are executed. */
#include <assert.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define G_N_ELEMENTS(a) (sizeof(a) / sizeof((a)[0]))
typedef struct {
    union { uint8_t u8; uint16_t u16; uint32_t u32; } data;
} qemu_plugin_mem_value;
static unsigned task[] = {0x19d82e4, 0x19d90a4, 0, 0};
static FILE *out;
static unsigned lookups;
static unsigned stamp(void) { return 123; }
static int64_t g_get_monotonic_time(void) { return 456; }
static unsigned qemu_plugin_mem_is_store(unsigned mi) { return mi >> 8; }
static unsigned qemu_plugin_mem_size_shift(unsigned mi) { return (mi >> 4) & 3; }
static qemu_plugin_mem_value qemu_plugin_mem_get_value(unsigned mi)
{
    qemu_plugin_mem_value v;
    v.data.u32 = mi & 15;
    ++lookups;
    return v;
}
static void sample(unsigned cpu, unsigned pc, uint64_t va, unsigned mi)
{
#include "cp-exposure.inc"
}
int main(void)
{
#ifdef _MSC_VER
    if (fopen_s(&out, "cp-exposure-synthetic.tsv", "w+") != 0) return 1;
#else
    out = fopen("cp-exposure-synthetic.tsv", "w+");
#endif
    assert(out);
    sample(4,0x861c06,0x1653f3c,0x20);
    sample(1,0x861c06,0x1653f3c,0x20);
    sample(0,0x861c08,0x1653f3c,0x20);
    assert(!lookups);
    for(unsigned i=0; i<5; ++i) sample(0,0x861c06,0x1653f3c,0x20);
    sample(0,0x861c06,0x1653f3c,0x22);
    sample(0,0x861c0c,0x1650000,0x102);
    sample(0,0x861c3a,0x1650000,0x100);
    for(unsigned i=0; i<5; ++i) sample(1,0x33e1ae,0x157ace4,0x122);
    assert(lookups==13);
    rewind(out);
    char line[200];
    unsigned count=0, value=0, cleared=0, repeated=0;
    while(fgets(line,sizeof line,out)) {
        ++count;
        value += strstr(line,"ae_R 861c06 1653f3c 2 456 2 6")!=NULL;
        cleared += strstr(line,"ae_W 861c3a 1650000 0 456 0 1")!=NULL;
        repeated += strstr(line,"ae_W 33e1ae 157ace4 2 456 2 ")!=NULL;
    }
    fclose(out);
    assert(count==12 && value==1 && cleared==1 && repeated==5);
    puts("PASS CP exposure observer: CPU/task/PC isolation, transitions, overrides, repeated requests");
    return 0;
}
