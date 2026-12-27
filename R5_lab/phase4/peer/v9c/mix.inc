/* SPDX-License-Identifier: GPL-2.0-only
 * VFXMIX 0..2. Port indices 190..198, cf. 0x1115d78. The output
 * transfer uses slot 3; vector +118+i is cleared by b70648..b70e5e.
 * Transfer only the armed CP OSD streams, never a host overlay. */
#include "mix-rgba.h"
typedef struct {
    MemoryRegion bar;
    uint32_t base;
    qemu_irq irq;
    AifB port;
    unsigned requests,completed,blocked;
} MixC;
static bool mix_transfer_c(MixC *s)
{
    PanelCfgC *cfg=panel_cfg_c[(s->base-0xf5540000u)>>16];
    uint32_t *regs=cfg->r;
    MixPlaneC a,b,d;
    if(regs[1]!=0x180 || regs[0x7c/4]!=0x3000000 || regs[0xb8/4]!=0x40004000 ||
       regs[0x80/4]!=0x130011 || regs[0x100/4]!=0x1020016b || !regs[0x118/4] ||
       !mix_plane_c(s->port.channel[0],false,&a) ||
       !mix_plane_c(s->port.channel[1],false,&b) ||
       !mix_plane_c(s->port.channel[3],true,&d) ||
       a.bytes!=b.bytes || a.bytes!=d.bytes || a.rows!=b.rows || a.rows!=d.rows)
        return false;
    g_autofree uint8_t *data=g_malloc(3*d.bytes);
    uint8_t *first=data,*second=first+d.bytes,*out=second+d.bytes;
    uint32_t ha=2166136261u,hb=ha,hd=ha;
    for(unsigned y=0;y<d.rows;y++){
        if(address_space_read(&address_space_memory,a.addr+y*a.pitch,
                   MEMTXATTRS_UNSPECIFIED,first,a.bytes)!=MEMTX_OK ||
           address_space_read(&address_space_memory,b.addr+y*b.pitch,
                   MEMTXATTRS_UNSPECIFIED,second,b.bytes)!=MEMTX_OK)return false;
        for(unsigned x=0;x<d.bytes;x+=2)
            stw_le_p(out+x,mix_over_c(lduw_le_p(first+x),lduw_le_p(second+x)));
        if(address_space_write(&address_space_memory,d.addr+y*d.pitch,
                   MEMTXATTRS_UNSPECIFIED,out,d.bytes)!=MEMTX_OK)return false;
        ha=mix_stamp_c(ha,first,a.bytes);
        hb=mix_stamp_c(hb,second,b.bytes);
        hd=mix_stamp_c(hd,out,d.bytes);
    }
    for(unsigned i=0;i<4;i++)if(i!=2)s->port.channel[i][0]&=~1u;
    s->port.common[0]|=0x1011;
    if(++s->completed<=128 || !(s->completed&(s->completed-1)))
        fprintf(stderr,"R5CP9 VFXMIX done unit=%u n=%u a=%"PRIx64" b=%"PRIx64" dst=%"PRIx64" bytes=%u rows=%u pitch=%u,%u,%u hash=%08x,%08x,%08x status=%x en=%x time=%"PRId64" host=%"PRId64"\n",
           cfg->unit,s->completed,a.addr,b.addr,d.addr,d.bytes,d.rows,a.pitch,b.pitch,d.pitch,
           ha,hb,hd,s->port.common[0],s->port.common[2],now9(),g_get_monotonic_time());
    return true;
}
static MemTxResult mix_rw_c(void *o,hwaddr a,uint64_t *v,unsigned n,bool wr)
{
    MixC *s=o;
    if(n!=4 || (a>=0x300 && a<0x380) ||
       !aif_access_b(&s->port,s->base,4,a,v,wr)){
        fprintf(stderr,"R5CP9 VFXMIX unhandled base=%x off=%x n=%u wr=%u\n",
                s->base,(unsigned)a,n,wr);
        return MEMTX_ERROR;
    }
    if(wr && a>=0x200 && !(a&127) && (*v&1) && ++s->requests<=20){
        unsigned ch=(a-0x200)>>7;
        uint32_t *d=s->port.channel[ch];
        fprintf(stderr,"R5CP9 VFXMIX arm base=%x ch=%u n=%u ct=%x mask=%x cfg=%x,%x addr=%x:%x span=%x,%x,%x,%x time=%"PRId64"\n",
                s->base,ch,s->requests,d[0],s->port.common[2],d[3],d[5],d[6],d[8],d[9],d[10],d[11],d[12],now9());
    }
    if(wr && a==0x380 && (*v&1) && !mix_transfer_c(s) && ++s->blocked<=4)
        fprintf(stderr,"R5CP9 VFXMIX pending base=%x controls=%x,%x,%x\n",
                s->base,s->port.channel[0][0],s->port.channel[1][0],s->port.channel[3][0]);
    if(wr)qemu_set_irq(s->irq,(s->port.common[0]&s->port.common[2])!=0);
    return MEMTX_OK;
}
static MemTxResult mix_rd_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{return mix_rw_c(o,a,v,n,false);}
static MemTxResult mix_wr_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{return mix_rw_c(o,a,&v,n,true);}
BUS9(mix_ops_c,mix_rd_c,mix_wr_c);
static void r5_mix_c(MachineState *m,DeviceState *dist)
{
    for(unsigned i=0;i<3;i++){
        MixC *s=g_new0(MixC,1);
        s->base=0xf5540000+i*0x10000;
        s->irq=qdev_get_gpio_in(dist,118+i-32);
        memory_region_init_io(&s->bar,OBJECT(m),&mix_ops_c,s,"r5-vfxmix",0x400);
        memory_region_add_subregion(get_system_memory(),s->base,&s->bar);
    }
}
