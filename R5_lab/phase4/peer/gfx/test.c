/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define R5_SP 1
#define R5_SHORT 1
#include "cm.h"
static int clear(void *ctx,R5Engine *e){
    unsigned *count=ctx;
    assert(e->pe[0xb10]==0xe1 && e->pe[0xb12]==0x3b9a8100);
    assert(e->pe[0xb13]==0x01df027f && !e->pe[0xb01] && !e->pe[0xb14]);
    ++*count;
    return 0;
}
int main(void){
    const uint32_t p[]={
        0x0710e000,1,R5_PAD,0x0b07e000,0,R5_PAD,0x0b01e000,0,R5_PAD,
        0x0b10e000,0xe1,R5_PAD,0x0b12e000,0x3b9a8100,R5_PAD,0x0b13e000,0x01df027f,R5_PAD,
        0x0b14e000,0,R5_PAD,0x0b00e000,1,R5_PAD,0x080ae000,0x80000000,R5_PAD,
        0xe000,0,R5_PAD,0xe000,1,R5_PAD};
    R5Engine e={0};
    unsigned bad=0,count=0;
    assert(r5_cmf_size(0x4000001d,0x0e775900)==30);
    assert(r5_cmf_size(0x40000002,0x0e775980)==3);
    assert(!r5_cmf_size(0x00000002,0x0e775980));
    assert(!r5_cmf_size(0x40000002,0x3fffffff));
    assert(!r5_cmf_size(0x40000002,0x00000001));
    assert(!r5_range(R5_HI,1)&&!r5_range(0,0));
    assert(r5_range(R5_HI-1,1)&&!r5_range(R5_HI-1,2));
    e.enable=0x01111000;
    assert(!r5_cmf_pe(&e,p,30,clear,&count,&bad));
    r5_engine_drain(&e);
    assert(count==1&&!r5_level(&e));
    assert(!r5_cmf_pe(&e,p+30,3,clear,&count,&bad));
    assert(e.pending==R5_PE_BIT&&!r5_level(&e));
    r5_engine_drain(&e);
    assert(count==1&&r5_level(&e));
    e.status=0;
    assert(r5_cmf_pe(&e,p+30,2,clear,&count,&bad)&&!e.pending);
    uint32_t unknown[]={0xffffffff,1,R5_PAD};
    assert(r5_cmf_pe(&e,unknown,3,clear,&count,&bad)&&!e.pending);
    puts("CMF_CHECK clear=1 irq=1 truncated=blocked unknown=blocked bounds=ok");
    return 0;
}
