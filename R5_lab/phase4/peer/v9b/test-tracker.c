/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <assert.h>
#define R5_TRACKER_SELFTEST
typedef int MemoryRegion,MemTxResult,MemTxAttrs;
typedef uint64_t hwaddr;
enum {MEMTX_OK,MEMTX_ERROR};
static int64_t now9(void){return 0;}
#include "tracker.inc"
int main(void)
{
    TrackerB s={0};
    uint64_t v=~0ull;
    unsigned lane[]={0x100,0x140,0x200,0x300,0x400,0x500,0x600};
#define R(a) tracker_read_b(&s,a,&v,4,0)
#define W(a,x) tracker_write_b(&s,a,x,4,0)
    assert(!R(0x84) && !v && s.checks==1);
    for(unsigned i=0;i<512;i++)assert(!W(0x1000+4*i,123+i));
    for(unsigned i=0;i<512;i++)assert(!R(0x1000+4*i) && v==123+i);
    for(unsigned i=0;i<7;i++){
        s.lane[i].pending=0xa5;
        assert(!W(lane[i]+4,5) && !R(lane[i]+4) && v==0xa0);
        assert(!W(lane[i]+4,0xff) && !R(lane[i]+4) && !v);
        assert(!W(lane[i]+8,i+1) && !W(lane[i]+16,32+i));
    }
    for(unsigned i=0;i<7;i++){
        assert(!R(lane[i]+8) && v==i+1);
        assert(!R(lane[i]+16) && v==32+i);
    }
    assert(W(0xc,1) && W(0x84,1) && W(0x320,1) && W(0x1800,0));
    assert(!R(0x80) && !v && !R(0x320) && !v);
    assert(R(0x1800) && R(0x1001) && R(0x180) && R(0x184) && R(0x88));
    assert(tracker_read_b(&s,0x84,&v,2,0) && tracker_write_b(&s,0x1000,0,1,0));
    puts("PASS tracking TOP idle status, 512 words, 7 independent W1C/mask/control lanes, RO, bounds, strobes rejected");
}
