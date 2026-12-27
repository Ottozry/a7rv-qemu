/* SPDX-License-Identifier: GPL-2.0-only
 * Exercise the actual ImagerB snapshot together with the FG contact.
 * This is an isolated device test, not a QEMU or firmware run. */
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
static int64_t g_get_monotonic_time(void) { return 101; }
#include "fg.inc"
#define CP_CONTACTS9 1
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
#include "../imager.inc"

int main(void)
{
    QEMUTimer timer=0;
    int irq=0;
    ImagerB s={.shift=&timer,.irq=&irq};
    uint64_t v;
    ns=1000;
    assert(!img_write_b(&s,0x81cc,1,2,0));
    assert(!img_write_b(&s,0x81d0,0xffff,4,0));
    assert(!img_write_b(&s,0x81d4,0xabcd,4,0));
    assert(!img_write_b(&s,0x81d8,0x789a,4,0));
    assert(!img_write_b(&s,0x81e0,1,4,0));
    assert(fg9_edge(']',ns+10));
    ns+=20;
    assert(img_write_b(&s,0x81e0,1,4,0)==MEMTX_ERROR);
    assert(!fg9.sampled);
    ns+=22;
    assert(!img_read_b(&s,0x81e8,&v,4,0) && v==0xffff);
    assert(!img_write_b(&s,0x81e0,1,4,0));
    assert(fg9.sampled==1);
    ns+=42;
    assert(!img_read_b(&s,0x81e8,&v,4,0) && v==0);
    assert(!img_read_b(&s,0x81ec,&v,4,0) && v==0xabce);
    assert(!img_read_b(&s,0x81f0,&v,4,0) && v==0x789a);
    assert(!img_read_b(&s,0x81d0,&v,4,0) && v==0xffff);
    assert(!img_write_b(&s,0x81d0,0x3210,4,0));
    assert(!img_write_b(&s,0x81e0,1,4,0));
    ns+=42;
    assert(!img_read_b(&s,0x81e8,&v,4,0) && v==0x3210);
    assert(!img_read_b(&s,0x81ec,&v,4,0) && v==0xabcd);
    p2s_complete_b(&s);
    assert(!irq && !timer);
    puts("PASS FG0 actual MMIO, stable preload, busy rejection, independent second channel");
    return 0;
}
