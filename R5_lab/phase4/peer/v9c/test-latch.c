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
int main(void)
{
    QEMUTimer timer=0;
    int irq=0;
    ImagerB s={.shift=&timer,.irq=&irq};
    uint64_t v;
    assert(!img_write_b(&s,0x81cc,1,2,0));
    assert(!img_write_b(&s,0x80e4,0x4401,4,0));
    assert(!img_write_b(&s,0x81d0,0xabcd0123,4,0));
    assert(!img_write_b(&s,0x81d4,0x4567,4,0));
    assert(!img_write_b(&s,0x81e0,1,4,0));
    ns=41;
    assert(!img_read_b(&s,0x81e0,&v,4,0) && v);
    assert(img_write_b(&s,0x81e0,1,4,0)==MEMTX_ERROR);
    assert(!img_write_b(&s,0x81d0,0x4321,4,0));
    ns=42;
    assert(!img_read_b(&s,0x81e0,&v,4,0) && !v);
    assert(!img_read_b(&s,0x81e4,&v,4,0) && v==0x4400);
    assert(!img_read_b(&s,0x81e8,&v,4,0) && v==0x123);
    assert(!img_read_b(&s,0x81ec,&v,4,0) && v==0x4567);
    assert(!img_read_b(&s,0x8204,&v,4,0) && !v);
    assert(!img_write_b(&s,0x81e0,1,4,0));
    ns=84;
    assert(!img_read_b(&s,0x81e8,&v,4,0) && v==0x4321);
    assert(img_write_b(&s,0x81e8,1,4,0)==MEMTX_ERROR);
    assert(img_write_b(&s,0x81e0,2,4,0)==MEMTX_ERROR);
    assert(img_read_b(&s,0x81e4,&v,2,0)==MEMTX_ERROR);
    assert(img_read_b(&s,0x8208,&v,4,0)==MEMTX_ERROR);
    assert(img_read_b(&s,0x812c,&v,4,0)==MEMTX_ERROR);
    p2s_complete_b(&s);
    assert(!irq && !timer);
    puts("PASS 4.00 VD latch, busy, atomic halves, idle, read-only, bounds, IRQ isolation");
}
