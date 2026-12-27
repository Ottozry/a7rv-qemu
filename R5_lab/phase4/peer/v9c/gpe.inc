/* SPDX-License-Identifier: GPL-2.0-only
 * Two GPE command processors. bb23b0, bb2476, bb2922, bb2b08, bb2d5c,
 * bb2e68, bb30a8. Independent ring, draw and IRQ state per unit.
 * Synchronous FIFO drain, provisional capacity (driver batches <=60 words).
 */
#define R5_SP 1
#define R5_SPRITES 1
#include "../gfx/cm.h"
typedef struct GpeB {
    MemoryRegion bar;
    qemu_irq irq[2];
    uint32_t r[0x300/4], cfg[4096], state[16];
    unsigned unit, next, left, idx, commits, barriers;
    bool data;
    unsigned offered,consumed,draws,refused;
    R5Engine engine;
    R5Clip clip;
} GpeB;
#include "gpe-draw.inc"
static void gpe_line_b(GpeB *s)
{
    uint32_t *r=s->r;
    qemu_set_irq(s->irq[0],(r[0xc/4]&r[0x14/4])!=0);
    qemu_set_irq(s->irq[1],(r[0x100/4]&r[0x108/4])!=0);
}
static bool gpe_slot_b(hwaddr a)
{
    switch(a){
    case 0: case 0xc: case 0x10: case 0x14: case 0x18: case 0x20:
    case 0x58: case 0x60: case 0x70: case 0x74: case 0x78: case 0x7c:
    case 0x80: case 0x84: case 0xfc: case 0x100: case 0x104: case 0x108:
    case 0x2e0: case 0x2e4: case 0x2e8: return true;
    default:return false;
    }
}
static MemTxResult gpe_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    GpeB *s=o;
    if(n!=4 || !gpe_slot_b(a))return MEMTX_ERROR;
    *v=a==0 || a==0x60 ? 64 : s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult gpe_write_b(void *o,hwaddr a,uint64_t value,unsigned n,MemTxAttrs attrs)
{
    GpeB *s=o;
    uint32_t v=value, *pending=&s->r[0x14/4];
    if(n!=4 || !gpe_slot_b(a))return MEMTX_ERROR;
    switch(a){
    case 0x14: case 0x20: case 0x108:return MEMTX_ERROR;
    case 0x2e8: /* bb1a1e..bb1a3e sets paired two-bit selectors */
        if(v&~0x33u)goto unknown;
        s->r[a/4]=v;
        fprintf(stderr,"R5CP9 GPE%u pair=%02x base=%08x limit=%x\n",
                s->unit,v,s->r[0x70/4],s->r[0x74/4]);
        break;
    case 0x70:
        if(v!=s->r[a/4]){
            s->offered=s->consumed=s->refused=0;
            s->r[0x78/4]=0;
        }
        s->r[a/4]=v;break;
    case 0x78: /* 54c92a doorbell, no synthetic completion */
        if(!gpe_submit_c(s,v))goto unknown;
        break;
    case 0x10: *pending&=~v;break;
    case 0x104: s->r[0x108/4]&=~v;break;
    case 0:
        if(s->left){
            if(!s->next && v!=1)goto unknown;
            s->cfg[s->next]=v;
            if(!s->next && v==1){
                *pending|=1u<<24;
                if(s->commits++<3)fprintf(stderr,"R5CP9 GPE%u cfg fence mask=%08x\n",
                                           s->unit,s->r[3]);
            }
            s->next++;s->left--;
        }else if((v>>24)==0x48 && (v&0xfff) &&
                 ((v>>12)&0xfff)+(v&0xfff)<=4096){
            s->left=v&0xfff;
            s->next=(v>>12)&0xfff;
        }else if(v!=0xdecaface || !(s->r[6]&1))goto unknown;
        break;
    case 0x60:
        if(s->data){
            s->state[s->idx]=v;s->data=false;
        }else if((v&0xfff0ffff)==0xb000){
            s->idx=(v>>16)&15;s->data=true;
        }else if(v==0xd000){
            *pending|=1u<<28;
            if(s->barriers++<3)fprintf(stderr,"R5CP9 GPE%u state fence mask=%08x\n",
                                        s->unit,s->r[3]);
        }else if(v!=0xdecaface || !(s->r[6]&2))goto unknown;
        break;
    default: s->r[a/4]=v;
    }
    gpe_line_b(s);
    return MEMTX_OK;
unknown:
    fprintf(stderr,"R5CP9 GPE%u unsupported port=%x cmd=%08x\n",s->unit,(unsigned)a,v);
    return MEMTX_ERROR;
}
BUS9(gpe_ops_b,gpe_read_b,gpe_write_b);
static void r5_gpe_b(MachineState *m,DeviceState *dist)
{
    for(unsigned i=0;i<2;i++){
        GpeB *s=g_new0(GpeB,1);
        s->unit=i;
        for(unsigned j=0;j<2;j++)s->irq[j]=qdev_get_gpio_in(dist,123+2*i+j-32);
        memory_region_init_io(&s->bar,OBJECT(m),&gpe_ops_b,s,"r5-gpe",sizeof s->r);
        memory_region_add_subregion(get_system_memory(),0xf5500000+i*0x10000,&s->bar);
    }
}
