/* SPDX-License-Identifier: GPL-2.0-only
 * Video path config. b895c8 calls ba43c4. IRQ 160 at e756b4 -> ba2400.
 * Boot flags, field latches and W1C only. No ready or frame IRQ injection.
 */
#include "display/vph-regs.inc"
#include "panel-time.h"
/* PBL rows 233..240. 529532..52957e => b2b006 => b2a4c0.
 * The AIFs use indirect addresses, absent from the fixed MMIO mask.
 * Let the two port windows take priority over the surrounding bank. */
typedef struct {
    MemoryRegion aperture;
    uint32_t base,enabled;
    AifB regs;
    uint32_t generation[2];
    PanelLatchC latched;
    QEMUTimer *scan;
    const uint32_t *mtg;
    unsigned canceled;
} PanelPortC;
static PanelPortC *panel_ports_c[2];
#include "scanout.inc"
static MemTxResult panel_access_c(void *o,hwaddr a,uint64_t *v,unsigned n,bool wr)
{
    PanelPortC *p=o;
    /* b837aa..b837c0 reads the inactive bank and the descriptor of
     * port 6 even though no PBL maps it for transfers. */
    if(!wr && n==4 && p->base==0xf42a1000){
        if(a==4){*v=p->regs.common[1];return MEMTX_OK;}
        if(a==0x520 || a==0x524 || a==0x528){
            *v=p->regs.channel[6][(a&127)/4];
            return MEMTX_OK;
        }
    }
    if(n!=4 || a>=0x600 || (a>=0x200 && !(p->enabled&(1u<<((a-0x200)/128)))) ||
       !aif_access_b(&p->regs,p->base,8,a,v,wr)){
        fprintf(stderr,"R5CP9 VPH AIF unhandled addr=%x size=%u\n",p->base+(unsigned)a,n);
        return MEMTX_ERROR;
    }
    if(wr && a>=0x400 && a<0x500 && ((a&127)==0 ||
       ((a&127)==4 && (*v&(1u<<30)))))++p->generation[(a-0x400)/128];
    return MEMTX_OK;
}
static MemTxResult panel_rd_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{return panel_access_c(o,a,v,n,false);}
static MemTxResult panel_wr_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{return panel_access_c(o,a,&v,n,true);}
BUS9(panel_port_ops_c,panel_rd_c,panel_wr_c);
typedef struct { MemoryRegion bar; uint32_t r[0xac/4]; qemu_irq irq; } VphB;
static bool vph_slot_b(hwaddr a)
{
    switch(a){
    case 0x28: case 0x2c: case 0x30: case 0x38: case 0x70: case 0x88:
    case 0xa0: case 0xa4: case 0xa8: return true;
    default:return a<=0x10 || (a>=0x40 && a<=0x54) || (a>=0x5c && a<=0x94) || a==0x9c;
    }
}
static MemTxResult vph_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    VphB *s=o;
    if(n!=4 || (a&3) || !vph_slot_b(a))return MEMTX_ERROR;
    *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult vph_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    VphB *s=o;
    if(n!=4 || (a&3) || !vph_slot_b(a) || a==0xa0)return MEMTX_ERROR;
    if(a==0xa4)s->r[0xa0/4]&=~v;
    else if(a==0x2c)s->r[0x28/4]&=~v;
    else s->r[a/4]=v;
    qemu_set_irq(s->irq,(s->r[0xa0/4]&s->r[0xa8/4]&0xf0)!=0);
    return MEMTX_OK;
}
BUS9(vph_ops_b,vph_read_b,vph_write_b);
static void r5_vph_b(MachineState *m,DeviceState *dist)
{
    VphB *s=g_new0(VphB,1);
    s->irq=qdev_get_gpio_in(dist,160-32);
    memory_region_init_io(&s->bar,OBJECT(m),&vph_ops_b,s,"r5-video-ctrl",sizeof s->r);
    memory_region_add_subregion(get_system_memory(),0xf42a0000,&s->bar);
    r5_vph_regs_c(m);
    for(unsigned i=0;i<2;i++){
        PanelPortC *p=panel_ports_c[i]=g_new0(PanelPortC,1);
        p->base=i?0xf42a4000:0xf42a1000;
        p->enabled=i?0x07:0xba;
        if(!i)p->scan=timer_new_ns(QEMU_CLOCK_VIRTUAL,panel_due_c,p);
        memory_region_init_io(&p->aperture,OBJECT(m),&panel_port_ops_c,p,"r5-vph-aif",0x600);
        memory_region_add_subregion_overlap(get_system_memory(),p->base,&p->aperture,3);
    }
    /* No end status until a guest request has actually been processed. */
}
