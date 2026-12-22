/* SPDX-License-Identifier: GPL-2.0-only */
#include <string.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define DEVICE_TEST 1
#define R5_PANEL_CP 1
#define R5_PANEL_HANDLE 1
#define R5_LIRO_DISPLAY 1
#include "service.h"
static struct response out;
static int call(u32 task,u32 src,const u32 *q,u32 n){
    memset(&out,0,sizeof out);
    return business(&out,task,*q==0x2a?POOL_QUEUE:PANEL_REMOTE,src,(const u8*)q,n);
}
int main(void){
    const u32 ask[2]={0x2001},submit[2]={0x2002},bad[2]={0x2001,1};
    u32 extent[10]={0x2a,0,PANEL_ID};
    u32 tmp=0x828061cd,lookup=0x828261cd;
    assert(!call(417,PANEL_LOCAL,submit,8));
    assert(!call(417,lookup,extent,40));
    assert(!call(417,PANEL_LOCAL,ask,8));
    assert(!call(417,tmp,ask,7));
    assert(!call(417,tmp,bad,8));
    assert(!call(0,tmp,ask,8));
    assert(!call(417,tmp&~4095u,ask,8));
    for(u32 i=0;i<2048;i++){
        u32 owner=400+i%8;
        assert(call(owner,tmp,ask,8)==1);
        assert(out.n==32&&out.w[0]==0x6001&&!out.w[1]&&out.w[2]==PANEL_ID);
        for(int k=3;k<8;k++)assert(!out.w[k]);
        assert(!call(owner,tmp,ask,8));
        assert(!call(owner+1,lookup,extent,40));
        assert(!call(owner,PANEL_LOCAL,submit,8));
        assert(!call(owner,lookup,extent,36));
        extent[2]=0x8400;
        assert(!call(owner,lookup,extent,40));
        extent[2]=PANEL_ID;
        assert(call(owner,lookup,extent,40)==1);
        assert(out.n==40&&out.w[0]==0x802a&&out.w[2]==1&&out.w[3]==PANEL_ID);
        assert(out.w[6]==0xe0000000u&&!out.w[7]&&out.w[8]==(16u<<20));
        assert(!call(owner,lookup,extent,40));
        assert(!call(owner+1,PANEL_LOCAL,submit,8));
        assert(call(owner,PANEL_LOCAL,submit,8)==1&&!out.n);
        assert(!call(owner,PANEL_LOCAL,submit,8));
        assert(!r5_panel.owner&&!r5_panel.queried&&r5_panel.presents==i+1);
    }
    puts("LIRO_PANEL_CHECK count=2048 queue=ok extent=ok owner=ok ordering=ok collision=refused");
    return 0;
}
