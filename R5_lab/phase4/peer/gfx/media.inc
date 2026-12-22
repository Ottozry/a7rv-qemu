/* SPDX-License-Identifier: GPL-2.0-or-later
 * R5 resource accelerator.  Board wiring follows cxd90057.dtb, ldec.ko,
 * dma330.ko and the captured R5 transactions. The stream format, PL330
 * settings and end condition are informed by AlphaPrism E9421/E9442.
 * Only the camera's reserved resource arena and the input port are
 * reachable by the virtual DMA engine. No host devices/backends. */
#include "codec.h"
#ifdef R5_IRQ_TARGETS
#include "hw/intc/arm_gic_common.h"
/* The stock second-stage loader normally installs GICv2 CPU targets.
 * Initialize empty media SPI routes on the virtual board.
 * This does not enable, pend, acknowledge, or mask any interrupt. */
static void r5_media_reset(void *opaque){
    GICState *d=ARM_GIC_COMMON(opaque);
    static const unsigned ids[]={145,224
#ifdef R5_PAD_BOARD
        ,264,265
#endif
#ifdef R5_DESKTOP
        ,54
#endif
    };
    for(unsigned i=0;i<G_N_ELEMENTS(ids);i++){
        unsigned id=ids[i];
        if(d->num_irq>id && !d->irq_target[id]){
            unsigned mask=g_getenv("R5_IRQ_AP")?4:1;
            if(id==264||id==265||id==54)mask=2;
            d->irq_target[id]=mask;
            fprintf(r5_gfx->trace,"GIC_RESET irq=%u cpus=%u\n",id,mask);
        }
    }
}
#endif
typedef struct R5Media {
    MemoryRegion bus,arena,ap,port,regs;
    qemu_irq irq;
    QEMUTimer *tick;
    FILE *trace;
    uint32_t r[64],target;
    unsigned job, errors,progress;
    R5Stream stream;
    uint8_t *input,*output;
    size_t written;
    bool active;
} R5Media;
static void r5_ldec_halt(R5Media *m){
    timer_del(m->tick);
    m->active=false;
    g_clear_pointer(&m->output,g_free);
}
static void r5_ldec_reject(R5Media *m,const char *what){
    if(++m->errors<=32)fprintf(m->trace,"LDEC_REJECT job=%u reason=%s n=%zu used=%zu out=%zu cap=%zu\n",
                              m->job,what,m->written,m->stream.used,m->stream.made,m->stream.cap);
    r5_ldec_halt(m);
}
static void r5_ldec_level(R5Media *m){
    qemu_set_irq(m->irq,(m->r[0x34/4]&m->r[0x28/4]&1)!=0);
}
static void r5_ldec_decode(void *opaque){
    R5Media *m=opaque;
    if(!m->active)return;
    int rc=r5_stream(&m->stream,m->input,m->written,m->output);
    if(rc<0){
        r5_ldec_reject(m,"chunk");
        return;
    }
    if(!rc){
        if(m->progress++<3)fprintf(m->trace,"LDEC_PART job=%u n=%zu used=%zu out=%zu cap=%zu\n",
                                   m->job,m->written,m->stream.used,m->stream.made,m->stream.cap);
        return;
    }
    size_t n=m->stream.made;
    if(!r5_asset_in_ram(m->target,n)||address_space_write(&address_space_memory,
            R5_BUS_BASE+m->target,MEMTXATTRS_UNSPECIFIED,m->output,n)!=MEMTX_OK){
        r5_ldec_reject(m,"dst");return;
    }
    if(m->job<=2048 || !(m->job&255)){
        g_autofree char *digest=g_compute_checksum_for_data(G_CHECKSUM_SHA256,m->output,n);
        fprintf(m->trace,"LDEC_DONE job=%u dst=%08x in=%zu out=%zu sha256=%s\n",
                m->job,m->target,m->written,n,digest);
    }
    r5_ldec_halt(m);
    m->r[0x34/4]|=1;
    r5_ldec_level(m);
}
static uint64_t r5_ldec_read(void *opaque,hwaddr off,unsigned size){
    R5Media *m=opaque;
    if(m->job<=2 && off<sizeof(m->r))fprintf(m->trace,"LD R %03x %08x\n",(unsigned)off,m->r[off>>2]);
    return off<sizeof(m->r)?m->r[off>>2]:0;
}
static void r5_ldec_write(void *opaque,hwaddr off,uint64_t value,unsigned size){
    R5Media *m=opaque;
    if(off>=sizeof(m->r))return;
    uint32_t v=value,old=m->r[off>>2];
    if(m->job<=2)fprintf(m->trace,"LD W %03x %08x\n",(unsigned)off,v);
    if(off==0x34)return;
    m->r[off>>2]=v;
    if(off==0x04 && (v&1)){
        if(m->active)r5_ldec_reject(m,"hold");
        m->r[0x34/4]=0;
    }else if(off==0x04 && (old&1)){
        uint32_t pages=m->r[0xc/4];
        m->job++;
        m->stream=(R5Stream){.cap=(size_t)pages*4096};
        m->written=m->progress=0;
        m->target=m->r[0x10/4];
        if(!pages || m->stream.cap>R5_DECODE_LIMIT ||
           !r5_asset_in_ram(m->target,m->stream.cap)){
            r5_ldec_reject(m,"range");return;
        }
        m->output=g_malloc(m->stream.cap);
        m->active=true;
        if(m->job<=8)fprintf(m->trace,"LDEC_BEGIN job=%u dst=%08x pages=%u\n",
                             m->job,m->target,pages);
    }else if(off==0x24 && (v&1)){
        if(m->active)r5_ldec_reject(m,"cancel");
    }else if(off==0x30){
        m->r[0x34/4]&=~v;
    }
    r5_ldec_level(m);
}
static MemTxResult r5_ldec_feed(void *opaque,hwaddr off,uint64_t value,unsigned size,MemTxAttrs attrs){
    R5Media *m=opaque;
    if(!m->active||off!=(m->written&0xffff)||size>8||size>R5_INPUT_LIMIT-m->written){
        r5_ldec_reject(m,"port");
        return MEMTX_ERROR;
    }
    uint64_t le=GUINT64_TO_LE(value);
    memcpy(m->input+m->written,&le,size);
    m->written+=size;
    timer_mod(m->tick,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
    return MEMTX_OK;
}
static MemTxResult r5_ldec_invalid(void *opaque,hwaddr off,uint64_t *val,unsigned size,MemTxAttrs attrs){
    *val=0;return MEMTX_ERROR;
}
static const MemoryRegionOps r5_ldec_port={
    .write_with_attrs=r5_ldec_feed,.read_with_attrs=r5_ldec_invalid,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=8,.unaligned=true},
    .impl={.min_access_size=1,.max_access_size=8,.unaligned=true},
};
static const MemoryRegionOps r5_ldec_regs={
    .read=r5_ldec_read,.write=r5_ldec_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
};
static void r5_media_install(MemoryRegion *sysmem,VirtMachineState *vms){
    if(!r5_gfx)return;
#ifdef R5_IRQ_TARGETS
    /* Device-tree resets run after the board's early reset callback on
       QEMU 11.1. Run the board defaults at virtual time zero instead. */
    QEMUTimer *poweron=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_media_reset,vms->gic);
    timer_mod(poweron,0);
#endif
    R5Media *m=g_new0(R5Media,1);
    m->trace=r5_gfx->trace;
    m->input=g_malloc(R5_INPUT_LIMIT);
    m->tick=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_ldec_decode,m);
    m->irq=qdev_get_gpio_in(vms->gic,224-32);
    Object *owner=OBJECT(vms);
    memory_region_init_io(&m->regs,owner,&r5_ldec_regs,m,"r5-ldec",4096);
    memory_region_add_subregion_overlap(sysmem,0xf1055000,&m->regs,3);
    memory_region_init(&m->bus,owner,"r5-ldec-bus",UINT64_C(1)<<32);
    memory_region_init_alias(&m->arena,owner,"r5-ldec-ddr",sysmem,
                            R5_BUS_BASE+0x10200000,0x9e00000);
    memory_region_add_subregion(&m->bus,0x10200000,&m->arena);
    /* The source (e.g. 59e27278) is allocated by the application.
       Expose the alias read-only to this bus. */
    memory_region_init_alias(&m->ap,owner,"r5-ldec-source",sysmem,
                             UINT64_C(0x540000000),0x80000000);
    memory_region_set_readonly(&m->ap,true);
    memory_region_add_subregion(&m->bus,0x40000000,&m->ap);
    memory_region_init_io(&m->port,owner,&r5_ldec_port,m,"r5-ldec-input",0x10000);
    memory_region_add_subregion(&m->bus,0xfc000000,&m->port);
    for(unsigned i=0;i<2;i++){
        DeviceState *ctl=qdev_new("pl330");
        SysBusDevice *dev=SYS_BUS_DEVICE(ctl);
        qdev_prop_set_uint32(ctl,"num_chnls",8);
        qdev_prop_set_uint8(ctl,"num_events",8);
        qdev_prop_set_uint8(ctl,"num_periph_req",32);
        qdev_prop_set_uint8(ctl,"data_width",64);
        qdev_prop_set_uint8(ctl,"mgr_ns_at_rst",1);
        qdev_prop_set_uint32(ctl,"PNS",UINT32_MAX);
        qdev_prop_set_uint32(ctl,"INS",UINT32_MAX);
        object_property_set_link(OBJECT(ctl),"memory",OBJECT(&m->bus),&error_abort);
        sysbus_realize_and_unref(dev,&error_fatal);
        sysbus_mmio_map_overlap(dev,0,0xf1056000+4096*i,3);
        unsigned irq=i?113:80;
        /* Only channel completions are connected. The abort line on this
         * board is not inferred from event zero. */
        for(unsigned ch=0;ch<8;ch++)
            sysbus_connect_irq(dev,ch+1,qdev_get_gpio_in(vms->gic,irq+ch));
    }
    fprintf(m->trace,"MEDIA LDEC=0xf1055000 IRQ=224 PL330=0xf1056000,0xf1057000\n");
}
