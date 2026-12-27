/* SPDX-License-Identifier: GPL-2.0-only
 * Image IDT register interface, 4.00. The incoming address is written
 * by the CP from BK4, never from the host's idea of an IDT program.
 * Keep configuration, notify requests and completions distinct.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t reg[0x1800/4];
    unsigned count,clears,commands;
} IdtB;
#ifndef R5_IDT_TEST
#include "idt-bind.inc"
#endif
static unsigned idt_lane_b(unsigned a)
{
    if(a>=0x100 && a<0x140)return 0x100;
    if(a>=0x140 && a<0x180)return 0x140;
    if(a>=0x200 && a<0x700)return a&~255u;
    return 0;
}
static MemTxResult idt_access_b(IdtB *s,hwaddr a,uint64_t *v,unsigned n,bool wr)
{
    if(a>=0x1800 || n!=4 || (a&3))return MEMTX_ERROR;
    uint32_t *x=&s->reg[a/4];
    if(a>=0x1000){ /* 776d40 clears 512 words, 776d5a indexed load */
        if(wr){
            *x=*v;
            if(!*x && ++s->clears==512)
                fprintf(stderr,"R5CP9 IDT scratch 512 zero stores time=%"PRId64"\n",now9());
        }else *v=*x;
        return MEMTX_OK;
    }
    unsigned lane=idt_lane_b(a), k=a-lane;
    if(lane && (k==0 || k==4 || k==8 || k==0x10 || k==0x20 || k==0x24 ||
                k==0x28 || k==0x2c || a==0x380)){
        /* 776ca8 initializes all seven interrupt banks: status, W1C, mask. */
        if(!wr)*v=*x;
        else if(k==4)*x&=~(*v&255); /* 776b60..776bf2 W1C in place */
        else if(k==8 || k==0x10)*x=*v;
        else goto unknown;
    }else if(!lane && (a==0 || a==4 || a==8 || a==12 || a==0x30 ||
                        a==0x60 || a==0x80 || a==0x84)){
        if(!wr)*v=*x;
        else if(a==8)*x&=~*v;
        else if(a==12){
            if(*v&~0x7fULL)goto unknown;
            ++s->commands;
#ifndef R5_IDT_TEST
            idt_bell_c(s,(unsigned)*v);
#endif
            fprintf(stderr,"R5CP9 IDT command=%x n=%u time=%"PRId64"\n",
                    (unsigned)*v,s->commands,now9());
        }else if(a==0x80 || a==0x84)goto unknown;
        else {
            *x=(uint32_t)*v;
            if(a==4 && (*v&1))fprintf(stderr,
                "R5CP9 IDT enable address=%x:%08x time=%"PRId64"\n",
                s->reg[0x60/4]&3,s->reg[0x30/4],now9());
        }
    }else goto unknown;
    if(++s->count<=48 || !(s->count&(s->count-1)))
        fprintf(stderr,"R5CP9 IDT %c %03x=%x seq=%u time=%"PRId64"\n",
            wr?'W':'R',(unsigned)a,(unsigned)*v,s->count,now9());
    return MEMTX_OK;
unknown:
    fprintf(stderr,"R5CP9 IDT unknown %c %x size=%u value=%x\n",
            wr?'W':'R',(unsigned)a,n,wr?(unsigned)*v:0);
    return MEMTX_ERROR;
}
#ifndef R5_IDT_TEST
static MemTxResult idt_rd_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{ return idt_access_b(o,a,v,n,false); }
static MemTxResult idt_wr_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{ return idt_access_b(o,a,&v,n,true); }
BUS9(idt_ops_b,idt_rd_b,idt_wr_b);
static void r5_idt_b(MachineState *m)
{
    IdtB *s=g_new0(IdtB,1);
    image_idt_c=s;
    memory_region_init_io(&s->bar,OBJECT(m),&idt_ops_b,s,"r5-idt",0x1800);
    memory_region_add_subregion(get_system_memory(),0xf3590000,&s->bar);
}
#endif
