/* SPDX-License-Identifier: GPL-2.0-only
 * Unit test against the device itself without executing firmware. */
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#define R5_IMAGER_SELFTEST
typedef int MemoryRegion,MemTxResult,MemTxAttrs;
typedef uint64_t hwaddr;
typedef int *qemu_irq;
typedef int64_t QEMUTimer;
enum { MEMTX_OK, MEMTX_ERROR };
static int64_t ns;
static int64_t now9(void){return ns;}
static void timer_mod(QEMUTimer *t,int64_t v){*t=v;}
static void qemu_set_irq(qemu_irq i,int v){*i=v;}
static void stl_le_p(uint8_t *p,uint32_t n){memcpy(p,&n,4);}
#include "imager.inc"
static void timer_del(QEMUTimer *t){*t=-1;}
#include "auxclock.inc"
static void pulse(ImagerB *s,uint32_t a,uint32_t b,unsigned words)
{
    for(unsigned i=0;i<words;i++)
        assert(!img_write_b(s,0x340+4*i,i==0?a:i==1?b:0,4,0));
    assert(!img_write_b(s,0x808,1,4,0) && s->active);
    assert(!img_write_b(s,0x808,0,4,0));
    assert(!*s->irq);
    ns=*s->shift;p2s_complete_b(s);
    assert(*s->irq);
    assert(!img_write_b(s,0x904,1,4,0) && !*s->irq);
}
int main(void)
{
    QEMUTimer timer=0;
    int irq=0;
    uint64_t v;
    ImagerB s={.shift=&timer,.irq=&irq};
    assert(!img_write_b(&s,0x300,1,4,0));
    assert(!img_write_b(&s,0x800,3,4,0));
    assert(!img_write_b(&s,0x908,1,4,0));
    assert(img_read_b(&s,0xa00,&v,4,0));
    pulse(&s,0x03810481,0x00abe0,2);
    assert(s.sensor[0x3e0]==0xab);
    pulse(&s,0x03822b81,0xe0,12);
    assert(s.rx_bytes==20);
    pulse(&s,0x00810481,0x604f,2);
    assert(s.sensor[0x4f]==0x60);
    assert(!img_read_b(&s,0xa00,&v,4,0) && v==0xab);
    assert(!img_read_b(&s,0xa10,&v,4,0) && !v);
    assert(img_read_b(&s,0xa14,&v,4,0) && img_write_b(&s,0xa00,1,4,0));
    assert(img_read_b(&s,0xa00,&v,2,0));
    s.wire[6]=0x81;
    assert(!p2s_shift_b(&s,false));
    AuxClockB t={.line=&irq,.cmp=&timer,.channel=11};
    assert(!aux_write_b(&t,8,1000,4,0) && !aux_write_b(&t,0,0x1112,4,0));
    assert(timer-ns==1000000);
    ns=timer;aux_fire_b(&t);
    assert(irq && timer==-1 && !aux_read_b(&t,0,&v,4,0) && v==0x112);
    assert(!aux_write_b(&t,4,1,4,0) && !irq && timer==-1);
    assert(!aux_write_b(&t,0,0x1112,4,0) && timer-ns==1000000);
    assert(!aux_write_b(&t,0,0x1102,4,0));
    ns=timer;aux_fire_b(&t);
    assert(irq && timer-ns==1000000);
    assert(!aux_write_b(&t,4,1,4,0) && !irq && timer-ns==1000000);
    assert(!aux_write_b(&t,0,0x1132,4,0));
    ns=timer;aux_fire_b(&t);
    assert(timer-ns==(1LL<<32)*1000);
    puts("PASS P2S programmed readback, IRQ, RX retention, bounds, timer11 one-shot/periodic/wrap");
}
