/* SPDX-License-Identifier: GPL-2.0-only
 * Standalone deterministic check of the same device callbacks. No firmware. */
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#define R5_COUNTER_SELFTEST
typedef int MemoryRegion, MemTxResult, MemTxAttrs;
typedef uint64_t hwaddr;
typedef int *qemu_irq;
typedef int64_t QEMUTimer;
enum {MEMTX_OK, MEMTX_ERROR};
static int64_t ns;
static int64_t now9(void){return ns;}
static void timer_mod(QEMUTimer *t,int64_t v){*t=v;}
static void timer_del(QEMUTimer *t){*t=-1;}
static void qemu_set_irq(qemu_irq i,int v){*i=v;}
#include "counter.inc"
int main(void){
    QEMUTimer alarm=-1;
    int irq[3]={0};
    Counter9 c={.event=&alarm};
    for(int i=0;i<3;i++){
        EpochBank9 *b=&c.bank[i];
        b->parent=&c;
        b->compare_irq=&irq[i];
    }
    uint64_t v;
    assert(!time_write9(&c,8,0,4,0));
    assert(!time_write9(&c,0,UINT32_MAX-2,4,0));
    assert(!time_write9(&c,4,23,4,0));
    for(int i=0;i<3;i++){
        assert(!epoch_write9(&c.bank[i],0x100,0,4,0));
        assert(!epoch_write9(&c.bank[i],0xf8,1023,4,0));
    }
    assert(!time_write9(&c,8,1,4,0));
    EpochBank9 *b=&c.bank[1];
    assert(!epoch_write9(b,0x15c,2,4,0));
    assert(!epoch_write9(b,0x158,1,4,0));
    assert(alarm==5000);
    ns=4999;
    schedule9(&c);
    assert(!epoch_read9(b,0xe0,&v,4,0)&&v==1&&!irq[1]);
    ns=5000;
    schedule9(&c);
    assert(irq[1]&&!irq[0]&&!irq[2]&&alarm==-1);
    assert(!epoch_read9(b,0xf4,&v,4,0)&&v==512);
    assert(!epoch_write9(b,0xfc,512,4,0)&&!irq[1]);
    assert(!time_write9(&c,8,0,4,0));
    ns+=8000;
    assert(!time_read9(&c,0,&v,4,0)&&v==2);
    assert(epoch_write9(b,0x110,0x41,4,0)==MEMTX_ERROR);
    assert(epoch_read9(b,0x38,&v,4,0)==MEMTX_ERROR);
    assert(time_write9(&c,4,0x1ff,4,0)==MEMTX_ERROR);
    puts("PASS virtual ticks, wrap, compare bank, W1C, stop, reject unknown modes");
    return 0;
}
