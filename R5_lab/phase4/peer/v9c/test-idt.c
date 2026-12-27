/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <assert.h>
typedef int MemoryRegion;
typedef int MemTxResult;
typedef uint64_t hwaddr;
enum { MEMTX_OK, MEMTX_ERROR };
static int64_t now9(void){return 17;}
#define R5_IDT_TEST
#include "idt.inc"
static IdtB s;
static void put(unsigned k,uint64_t v)
{ assert(idt_access_b(&s,k,&v,4,true)==MEMTX_OK); }
static uint64_t get(unsigned k)
{ uint64_t v=0;assert(idt_access_b(&s,k,&v,4,false)==MEMTX_OK);return v; }
int main(void)
{
    uint64_t v=0;
    put(4,0);put(0,1);put(8,1u<<31);put(0x30,0x9139000);put(0x60,0);put(4,1);
    assert(get(0x30)==0x9139000 && get(4)==1 && get(8)==0);
    for(unsigned i=0;i<512;i++)put(0x1000+4*i,0);
    assert(s.clears==512);
    put(0x1000,123);put(0x17fc,567);assert(get(0x1000)==123&&get(0x17fc)==567);
    for(unsigned k=0x100;k<0x700;k=k==0x100?0x140:k==0x140?0x200:k+0x100){
        s.reg[(k+4)/4]=0x35;
        put(k+4,0x14);
        assert(get(k+4)==0x21);
        put(k+4,0xff);put(k+8,3);
        assert(!get(k+4)&&get(k+8)==3);
    }
    assert(!s.commands&&!get(0x84));
    assert(idt_access_b(&s,0x1800,&v,4,false)==MEMTX_ERROR);
    assert(idt_access_b(&s,0x1001,&v,4,false)==MEMTX_ERROR);
    puts("IDT PASS 512 scratch words, 7 W1C/enable pairs, address latch, no unsolicited result");
}
