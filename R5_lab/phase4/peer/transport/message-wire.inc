/* SPDX-License-Identifier: GPL-2.0-only
 * The simulated endpoint has only RAM and sideband pins. These are not
 * host PCI bindings. QEMU executes the guest's own DMA controller model.
 */
#ifdef R5_CARD
#include "limits8.h"
#endif
#include "message-peer.h"
#include "system/address-spaces.h"
typedef struct R5LinkEngine {
    struct r5_peer peer;
    uint32_t latch;
    unsigned requests;
    MemoryRegion queue, pins;
#ifdef R5_CARD
    MemoryRegion yc,jpeg;
#endif
    QEMUTimer *tick;
    unsigned scheduled[2];
    uint64_t write[8],read[8],fault;
    qemu_irq irq[2];
} R5LinkEngine;
static R5LinkEngine *r5_link;
#ifdef R5_LIVE
static QEMUTimer *r5_cp_clock;
static void r5_cp_advance(void *arg)
{
    R5LinkEngine *s=arg;
    timer_mod(r5_cp_clock,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+INT64_C(20000000));
    if(!s->peer.stopped) r5_imaging_tick(&s->peer);
}
#endif
void r5_link_io(uint64_t off,uint32_t channel,int rc);
void r5_link_io(uint64_t off,uint32_t channel,int rc)
{
    R5LinkEngine *s=r5_link;
    if(!s)return;
    if(rc){s->fault++;return;}
    if((off!=0x10&&off!=0x30)||channel>=8)return;
    uint64_t *count=(off==0x10?s->write:s->read)+channel;
    if(++*count<=4)
        fprintf(s->peer.log,"LINK_DMA ch=%u kind=%c n=%"PRIu64"\n",channel,off==0x10?'W':'R',*count);
}

static uint32_t r5_link_ticket(void)
{
    return pci_get_long(r5_record_peer->config+0xe0);
}
static int r5_link_read(uint64_t addr,void *data,uint32_t length)
{
    /* The only possible sources are virtual DDR inside this machine,
     * excluding the ring. No PCI memory, devices or host mapping here. */
    bool local=addr>=UINT64_C(0x400000000) && addr<=UINT64_C(0x500000000)-length;
    bool extra=addr>=UINT64_C(0x540000000) && addr<=UINT64_C(0x5c0000000)-length;
    if(!length || length>4096 || (!local&&!extra) ||
       (addr<R5_LINK_BASE+R5_LINK_RAM && addr+length>R5_LINK_BASE)) {
        fprintf(r5_link->peer.log,"LINK_DATA_RANGE ap=%"PRIx64" size=%u\n",addr,length);
        return 1;
    }
    return address_space_read(&address_space_memory,addr,MEMTXATTRS_UNSPECIFIED,
        data,length)!=MEMTX_OK;
}
static int r5_link_post(uint64_t addr,const void *data,uint32_t length)
{
    if((length!=4&&length!=32) || addr<R5_LINK_BASE || addr>R5_LINK_BASE+R5_LINK_RAM-length ||
       ((addr-R5_LINK_BASE)%R5_LANE_SIZE)+length>0x3cecu)return 1;
    return address_space_write(&address_space_memory,addr,MEMTXATTRS_UNSPECIFIED,
        data,length)!=MEMTX_OK;
}
static void r5_link_signal(unsigned channel)
{
    unsigned irq=92-channel;
    const gic_irq_state *s=&r5_dma_gic->irq_state[irq];
    if(r5_link->peer.raised[channel]<5)
        fprintf(r5_link->peer.log,"LINK_IRQ number=%u enabled=%x target=%x edge=%x pending=%x\n",
                irq,s->enabled,r5_dma_gic->irq_target[irq],s->edge_trigger,s->pending);
    qemu_set_irq(r5_link->irq[channel],1);
    qemu_set_irq(r5_link->irq[channel],0);
}
static void r5_link_tick(void *opaque)
{
    R5LinkEngine *s=opaque;
    for(unsigned i=0;i<2;i++){
        if(!s->scheduled[i])continue;
        s->scheduled[i]=0;
        int handled=r5_peer_process(&s->peer,i);
        if(s->requests<8 || handled<0)
            fprintf(s->peer.log,"LINK_WORK priority=%u packets=%d count=%u\n",
                    i,handled,s->peer.accepted);
        pci_set_long(r5_record_peer->config+0xe4,0x52500000|MIN(s->peer.presents,65535u));
    }
}
static uint64_t r5_link_pin_read(void *opaque,hwaddr off,unsigned size)
{
    R5LinkEngine *s=opaque;
    return off==0x10 ? s->latch : 0;
}
static void r5_link_pin_write(void *opaque,hwaddr off,uint64_t data,unsigned size)
{
    R5LinkEngine *s=opaque;
    if(off!=0x44&&off!=0x48)return;
    uint32_t old=s->latch;
    s->latch=off==0x44?old|data:old&~data;
    uint32_t changed=(s->latch^old)&0x0300;
    if(!changed)return;
    if(++s->requests<=15)
        fprintf(s->peer.log,"LINK_PIN n=%u off=%x data=%x latch=%x\n",s->requests,
            (uint32_t)off,(uint32_t)data,s->latch);
    if(changed&0x200)s->scheduled[0]=1;
    if(changed&0x100)s->scheduled[1]=1;
    if(!timer_pending(s->tick))timer_mod(s->tick,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+50000);
}
static const MemoryRegionOps r5_link_ops={
    .read=r5_link_pin_read,.write=r5_link_pin_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
};
static void r5_link_end(void)
{
    if(r5_link){
        R5LinkEngine *s=r5_link;
        fprintf(s->peer.log,"LINK_DMA_SUM w0=%"PRIu64" r0=%"PRIu64" r4=%"PRIu64" w5=%"PRIu64" fault=%"PRIu64"\n",
            s->write[0],s->read[0],s->read[4],s->write[5],s->fault);
        r5_peer_totals(&s->peer);
    }
}
static void r5_link_connect(VirtMachineState *vms,MemoryRegion *sysmem,PCIDevice *ep)
{
    if(!r5_gfx || !r5_gfx->trace || !r5_record_peer || r5_record_peer!=ep ||
       pci_get_long(ep->used+0xe4)||pci_get_long(ep->w1cmask+0xe4)||pci_get_long(ep->config+0xe4)){
        error_report("missing local display, ROM, or diagnostic slot");
        exit(1);
    }
    R5LinkEngine *s=r5_link=g_new0(R5LinkEngine,1);
    memory_region_init_ram(&s->queue,OBJECT(ep),"r5-queue-ram",R5_LINK_RAM,&error_fatal);
    memory_region_add_subregion(vms->bus->address_space_mem,R5_LINK_BASE,&s->queue);
#ifdef R5_CARD
    memory_region_init_ram(&s->jpeg,OBJECT(ep),"r5-sdf-jpeg",2u*JPEG_BANK8,&error_fatal);
    memory_region_add_subregion(vms->bus->address_space_mem,JPEG_BUS8,&s->jpeg);
    /* PCI channel 4 reads the decoder surfaces in the remote domain. */
    memory_region_init_ram(&s->yc,OBJECT(ep),"r5-sdf-yc",6u*0x4fb000,&error_fatal);
    memory_region_add_subregion(vms->bus->address_space_mem,0x1e100000,&s->yc);
#endif
    s->peer=(struct r5_peer){
#ifdef R5_CARD
        .yc=memory_region_get_ram_ptr(&s->yc),
#endif
        .remote=memory_region_get_ram_ptr(&s->queue),.read_ap=r5_link_read,.post_ap=r5_link_post,
        .signal_ap=r5_link_signal,.ticket=r5_link_ticket,.log=r5_gfx->trace,
    };
    pci_set_long(ep->wmask+0xe4,0);
    pci_set_long(ep->used+0xe4,0xffffffffU);
    pci_set_long(ep->config+0xe4,0x52500000u);
    memory_region_init_io(&s->pins,OBJECT(vms),&r5_link_ops,s,"r5-gpio18",0x50);
    memory_region_add_subregion_overlap(sysmem,0xf102f000,&s->pins,6);
    for(unsigned i=0;i<2;i++)s->irq[i]=qdev_get_gpio_in(vms->gic,92-32-i);
    s->tick=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_link_tick,s);
#ifdef R5_LIVE
    r5_cp_clock=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_cp_advance,s);
    timer_mod(r5_cp_clock,INT64_C(20000000));
#endif
    fprintf(s->peer.log,"LINK_START base=%"PRIx64" size=%x id=%x\n",R5_LINK_BASE,
            R5_LINK_RAM,pci_get_long(ep->config));
    atexit(r5_link_end);
}
