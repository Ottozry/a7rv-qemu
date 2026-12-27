/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <assert.h>
#include <stdbool.h>
typedef int MemTxResult;
typedef int *qemu_irq;
typedef int64_t QEMUTimer;
enum {MEMTX_OK,MEMTX_ERROR};
static int64_t ns;
static int64_t now9(void){return ns;}
static int64_t g_get_monotonic_time(void){return ns/1000;}
static void qemu_set_irq(int *i,int v){*i=v;}
static void timer_mod(QEMUTimer *t,int64_t v){*t=v;}
static void timer_del(QEMUTimer *t){*t=-1;}
#include "sgc.inc"
int main(void)
{
    uint32_t r[0x1100/4]={0};
    uint64_t v;
    int pin=0;
    int64_t due=-1;
    SgcB s={.irq=&pin,.edge=&due,.reg=r};
#define W(a,x) sgc_access_b(&s,a,&(uint64_t){x},4,true)
#define R(a) sgc_access_b(&s,a,&v,4,false)
    assert(!W(0x1000,1) && due==-1 && !pin);
    r[0x1020/4]=0x20c08ef;
    assert(!W(0x1010,1) && !W(0x100c,0x10001));
    assert(s.h==525 && s.v==2288 && due==33366667);
    ns=29167;
    assert(!W(0x1014,1) && !R(0x1014) && v==1);
    ns+=28;
    assert(!R(0x1014) && !v && !R(0x1018) && v==2);
    ns=due;sgc_edge_b(&s);
    assert(!pin && !R(0x48) && v==1 && !R(0x4c) && !v);
    assert(!W(0x50,1) && pin && !W(0x48,2) && pin && !W(0x48,1) && !pin);
    assert(!W(0x54,1) && due==66733334);
    ns=due;sgc_edge_b(&s);
    assert(pin && !W(0x48,1) && pin && !W(0x4c,1) && !pin);
    assert(s.frames==2 && due==100100000);
    assert(!W(0x100c,0x10000) && due==-1 && !R(0x1010) && !v);
    assert(!W(0x1014,1) && !R(0x1018) && v==0x3fff3fff);
    assert(W(0x1018,42) && W(0x1000,2) && W(0x100c,0x10002));
    puts("PASS SGC 525 x 2288, independent counter, 3 exact deadlines, pending, mask, W1C, stop, RO");
}
