/* SPDX-License-Identifier: GPL-2.0-only
 * Unit test against the device itself without executing firmware. */
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#define R5_SLVS_SELFTEST
typedef int MemoryRegion,MemTxResult,MemTxAttrs;
typedef uint64_t hwaddr;
typedef int *qemu_irq;
typedef int64_t QEMUTimer;
enum { MEMTX_OK, MEMTX_ERROR };
static int64_t ns;
static int64_t now9(void){return ns;}
#include "slvs.inc"
int main(void)
{
    SlvsB s={0};
    uint64_t v;
#define W(a,x) phy_write_b(&s,a,x,4,0)
#define R(a) phy_read_b(&s,a,&v,4,0)
#define L(a,x) slvs_write_b(&s,a,x,4,0)
    assert(!W(8,0x2800000) && !R(8) && v==0x800000);
    ns=999; assert(!R(8) && v==0x800000);
    ns=1000;assert(!R(8) && v==0x2800000);
    assert(!W(0xfc,1) && !W(0,0x8000) && !W(8,0));
    assert(!W(0x48,0x50000201) && !R(0x48) && !(v&1));
    assert(!W(0xd0,0x10) && !W(0xd0,1) && !R(0xd0) && v==0x11);
    ns+=1000;
    assert(!R(0xd0) && !v && !R(0x48) && (v&1));
    assert(!R(0x68) && !v && !R(0x148) && !v);
    for(unsigned k=0;k<=14;k+=2)
        assert(!L(0x670,1u<<k) && !L(0x678,1u<<k));
    assert(s.lane_strobes[0]==0x5555 && s.lane_strobes[1]==0x5555);
    assert(L(0x670,3) && L(0x678,0) && !s.commands);
    assert(!L(0x50,1) && !L(0x250,1) && !L(0x6d0,1));
    assert(!slvs_read_b(&s,0x6f0,&v,4,0) && v==1);
    assert(!slvs_read_b(&s,0x6f8,&v,4,0) && !v);
    assert(!W(0x4c,1) && !R(0x48) && !(v&1));
    assert(!L(0x6d0,1) && !slvs_read_b(&s,0x6f4,&v,4,0) && !v);
    assert(W(0xd0,1<<24) && R(0x44) && R(0x200) && L(0x700,1));
    puts("PASS SLVS calibration, lock predicates, command latency, isolation, reset, bounds");
}
