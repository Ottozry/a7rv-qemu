/* SPDX-License-Identifier: GPL-2.0-only
 * Standalone FG counter checks. No VM or guest execution. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
static int64_t g_get_monotonic_time(void) { return 101; }
#include "fg.inc"

static uint32_t regs[0x8208/4];
static uint32_t snapshot(unsigned n)
{
    fg9_snapshot(regs, n, 1000000 + n);
    return regs[0x81e8/4] | (regs[0x81ec/4] << 16);
}

int main(void)
{
    uint32_t expected[0x8208/4] = {0};
    assert(!fg9_edge('+', 0) && !fg9_edge('>', 0) && !fg9_edge(EOF, 0));
    assert(!fg9.edge);
    regs[0x81cc/4] = 1;
    regs[0x81d0/4] = 0xffff;
    regs[0x81d4/4] = 0x1234;
    regs[0x81f0/4] = 0x5678;
    memcpy(expected, regs, sizeof regs);
    assert(snapshot(1) == 0x1234ffffu);
    assert(fg9_edge(']', 100));
    assert(regs[0x81e8/4] == 0xffff && regs[0x81ec/4] == 0x1234);
    assert(snapshot(2) == 0x12350000u);
    assert(snapshot(3) == 0x12350000u);
    assert(fg9.sampled == 1);
    expected[0x81ec/4] = 0x1235;
    assert(memcmp(expected, regs, sizeof regs) == 0);
    assert(fg9_edge('[', 200));
    assert(snapshot(4) == 0x1234ffffu);
    regs[0x81d0/4] = regs[0x81d4/4] = 0;
    fg9_preload();
    assert(fg9_edge('[', 300));
    assert(snapshot(5) == UINT32_MAX);
    assert(fg9_edge(']', 400) && fg9_edge(']', 410));
    assert(snapshot(6) == 1);
    regs[0x81cc/4] = 0;
    assert(fg9_edge('[', 500));
    assert(snapshot(7) == 1 && fg9.sampled == 5);
    regs[0x81cc/4] = 1;
    assert(snapshot(8) == 0 && fg9.sampled == 6);
    assert(fg9_edge(']', 600));
    fg9_preload();
    assert(snapshot(9) == 0);
    puts("PASS FG0 split counter, signed edges, isolation, wrap, idle, preload");
    return 0;
}
