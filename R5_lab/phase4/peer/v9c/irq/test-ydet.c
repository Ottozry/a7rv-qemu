/* SPDX-License-Identifier: GPL-2.0-only
 * Offline host unit tests. No QEMU, CP execution or firmware files. */
#include "ydet.h"
#include <assert.h>
#include <stdio.h>
#include <math.h>

static unsigned level, calls, bad_sample;
static uint16_t constant(unsigned x, unsigned y, unsigned frame,
                         unsigned width, unsigned height)
{
    (void)x; (void)y; (void)frame; (void)width; (void)height;
    return (uint16_t)level;
}
static uint16_t scene(unsigned x, unsigned y, unsigned frame,
                      unsigned width, unsigned height)
{
    assert(width == 1568 && height == 904);
    assert(x == 15 + calls % 48 * 32 && y == calls / 48);
    assert(x < width && y < height);
    if (++calls == bad_sample) return 4096;
    unsigned raw = 64u + (x * 7u + y * 3u) % 512u;
    return (uint16_t)(raw << (frame - 75));
}
static void load154(uint32_t *reg)
{
    memset(reg, 0, 0xbe0);
    reg[0x18/4] = 0x00020000;
    reg[0x1c/4] = 0x0389061f;
    reg[0xd0/4] = 0x03880620;
    reg[0x800/4] = 1;
    reg[0x814/4] = reg[0x81c/4] = 1;
    reg[0x824/4] = 8;
    reg[0x828/4] = 1;
    reg[0x830/4] = 5;
    reg[0x838/4] = 2;
    reg[0x848/4] = 15;
    reg[0x84c/4] = 1536;
    reg[0x850/4] = 2;
    reg[0x854/4] = 904;
}
static void all_codes(void)
{
    const YdetC one = {1,1,0,0,1,1,1,1};
    YdetEdgesC custom;
    uint32_t out[40];
    for (unsigned i=0; i<=40; i++)
        custom.edge[i] = (uint16_t)(4096*i/40);
    for (level=0; level<4096; level++) {
        const YdetEdgesC *p = &ydet_log32_hypothesis_c;
        assert(ydet_count12_c(&one, 0, constant, p, out, 40));
        unsigned bin = 0;
        while (bin<31 && (double)level >= 4096.0*pow(2.0, ((double)bin-31.0)/4.0))
            ++bin;
        for (unsigned i=0; i<40; i++) assert(out[i] == (unsigned)(bin==i));
        assert(ydet_count12_c(&one, 0, constant, &custom, out, 40));
        bin = (40*(level+1)-1)/4096;
        for (unsigned i=0; i<40; i++) assert(out[i] == (unsigned)(bin==i));
    }
}

int main(void)
{
    enum { N = 0xbe0/4 };
    uint32_t reg[N] = {0}, prev[40], *out = reg+0x700/4;
    const YdetEdgesC *p = &ydet_log32_hypothesis_c;
    YdetC s;
    assert(!ydet_latch_c(&s, reg, N));
    load154(reg);
    assert(ydet_latch_c(&s, reg, N));
    assert(s.samples == 43392 && s.cols == 1536 && s.step == 32);
    reg[0x850/4] = 0; /* in-flight config writes apply only at next latch */
    reg[0x6fc/4] = reg[0x7a0/4] = 0x7351;
    assert(ydet_count12_c(&s, 75, scene, p, out, 40));
    assert(calls == 43392);
    memcpy(prev, out, sizeof(prev));
    calls = 0;
    assert(ydet_count12_c(&s, 76, scene, p, out, 40));
    assert(calls == 43392);
    unsigned sum = 0;
    for (unsigned i=0; i<40; i++) {
        sum += out[i];
        assert(out[i] == (i<4 ? 0 : prev[i-4]));
    }
    assert(sum == calls && sum*32 == 1536*904);
    assert(reg[0x6fc/4]==0x7351 && reg[0x7a0/4]==0x7351);
    memcpy(prev, out, sizeof(prev));
    calls = 0;
    bad_sample = 43392;
    assert(!ydet_count12_c(&s, 75, scene, p, out, 40));
    assert(!ydet_count12_c(&s, 75, scene, NULL, out, 40));
    assert(!ydet_count12_c(&s, 75, NULL, p, out, 40));
    assert(!ydet_count12_c(&s, 75, scene, p, out, 39));
    YdetEdgesC broken = *p;
    broken.edge[17] = 11;
    assert(!ydet_count12_c(&s, 75, scene, &broken, out, 40));
    assert(!ydet_latch_c(&s, reg, N));
    assert(!ydet_count12_c(&s, 75, scene, p, out, 40));
    assert(!memcmp(prev, out, sizeof(prev)));
    const unsigned invalid[][2] = {
        {0x800,0},{0x810,3},{0x814,0},{0x81c,0},{0x830,4},{0x830,8},
        {0x848,33},{0x848,UINT32_MAX},{0x84c,0},{0x84c,1537},
        {0x850,3},{0x854,905},{0x854,UINT32_MAX},{0x1c,0},{0xd0,0}
    };
    for (unsigned i=0; i<sizeof(invalid)/sizeof(invalid[0]); i++) {
        load154(reg);
        reg[invalid[i][0]/4] = invalid[i][1];
        assert(!ydet_latch_c(&s, reg, N));
        assert(s.samples==0);
    }
    load154(reg);
    reg[0x810/4] = 0;
    reg[0x818/4] = reg[0x820/4] = reg[0x83c/4] = 0;
    assert(!ydet_latch_c(&s, reg, 0x854/4));
    assert(ydet_latch_c(&s, reg, N));
    all_codes();
    puts("OK: run154 48x904=43392, 2x irradiance -> +4 test bins, 4096 codes x 2 profiles, invalid input refused");
    return 0;
}
