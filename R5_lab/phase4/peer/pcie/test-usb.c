/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "offline-usb.h"
#include <stdio.h>
#include <assert.h>

static R5Disconnected board;
static uint32_t rd(uint32_t off,unsigned size,unsigned now)
{
    uint32_t x;
    assert(r5_usb_get(&board,off,size,&x,now));
    return x;
}
static void wr(uint32_t off,unsigned size,uint32_t x,unsigned now)
{
    assert(r5_usb_put(&board,off,size,x,now));
}
int main(void)
{
    uint32_t tmp;
    r5_usb_default(&board);
    assert(rd(R5_OTG,1,0)==0x40);
    assert(rd(R5_OTG+7,1,0)==0);
    assert(rd(R5_OTG+0xc120,4,0)==0x5533330a);
    wr(R5_OTG+0xc122,2,0x5531,0);
    assert(rd(R5_OTG+0xc120,4,0)==0x5533330a);
    assert(rd(R5_OTG+0xcc0c,4,0)==1);
    assert(rd(R5_OTG+0xc70c,4,0)==1u<<22);
    assert(rd(R5_U31,4,0)==0);
    wr(R5_U31,4,R5_INIT,1);
    assert(rd(R5_U31,4,2)==0);
    wr(R5_U31,4,R5_PARA,3);
    assert(rd(R5_U31,4,40002)==R5_PARA);
    assert(rd(R5_U31,4,40003)==(R5_PARA|R5_INIT));
    wr(R5_U31,4,0,40009);
    assert(rd(R5_U31,4,40010)==R5_INIT);
    assert(board.phy_start==1 && board.phy_done==1);
    wr(R5_TCA+0x14,4,4,40100);
    assert(!rd(R5_TCA+8,4,40101));
    wr(R5_TCA+0x14,4,16,40102);
    assert(board.tca_acks==1 && rd(R5_TCA+8,4,40103)==1);
    wr(R5_TCA+8,4,1,40104);
    assert(!rd(R5_TCA+8,4,40105));
    wr(R5_OTG+0xc704,4,R5_URST,40106);
    assert(rd(R5_OTG+0xc704,4,80105)==R5_URST);
    assert(rd(R5_OTG+0xc704,4,80106)==0 && board.softreset==1);
    wr(R5_CR,4,0xabcd1234,90000);
    wr(R5_CR+1,1,0x41,90001);
    assert(rd(R5_CR,4,90002)==0xabcd4134);
    assert(!r5_usb_get(&board,R5_CR+1,4,&tmp,0));
    assert(!r5_usb_get(&board,0x1000,1,&tmp,0));
    assert(!r5_usb_put(&board,0x3c000,2,1,0));
    assert(!r5_usb_put(&board,0x51000,4,1,0));
    assert(!r5_usb_put(&board,0x50fff,8,1,0));
    puts("USB offline, SRAM timing, extents, soft reset, TCA and no cable OK");
}
