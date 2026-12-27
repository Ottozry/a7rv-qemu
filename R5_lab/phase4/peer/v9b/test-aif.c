/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <inttypes.h>
#include <stdio.h>
static int64_t now9(void){return 11;}
#include "aif.inc"
int main(void)
{
    AifB s={0};
    uint64_t v=0;
    assert(aif_access_b(&s,0xf4341000,2,0x204,&v,false)&&!v);
    assert(!aif_access_b(&s,0xf4341000,2,0x300,&v,true));
    assert(!aif_access_b(&s,0xf4341000,2,0x212,&v,false));
    assert(!aif_access_b(&s,0xf4341000,2,0x24c,&v,false));
    assert(aif_access_b(&s,0xf4341000,2,0x21c,&v,false)&&!v);
    assert(!aif_access_b(&s,0xf4341000,2,0x21c,&v,true));
    for(unsigned k=0xc;k<=0x24;k+=4){
        if(k==0x10 || k==0x1c)continue;
        v=k*9;
        assert(aif_access_b(&s,0xf4341000,2,0x200+k,&v,true));
        v=0;
        assert(aif_access_b(&s,0xf4341000,2,0x200+k,&v,false)&&v==k*9);
    }
    v=0xff;
    assert(aif_access_b(&s,0xf4341000,2,8,&v,true));
    assert(aif_access_b(&s,0xf4341000,2,0,&v,true));
    assert(!s.common[0]&&s.common[2]==0xff);
    v=0x80000100;
    assert(aif_access_b(&s,0xf4341000,2,0x228,&v,true));
    v=1;
    assert(aif_access_b(&s,0xf4341000,2,0x200,&v,true));
    assert(s.arms==1&&s.channel[0][10]==0x80000100&&!s.channel[1][10]);
    assert(!s.channel[0][1]&&!s.channel[0][2]&&!s.common[0]);
    v=0x40000000;
    assert(aif_access_b(&s,0xf4341000,2,0x204,&v,true));
    assert(!s.channel[0][0]&&!s.channel[0][1]);
    puts("AIF PASS channel limits, alignment, enable, W1C, independent descriptors, stop, no synthetic completion");
}
