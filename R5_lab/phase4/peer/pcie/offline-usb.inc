/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "offline-usb.h"
typedef struct {
    MemoryRegion io[3];
    R5Disconnected bus;
    unsigned accesses, rejected;
    struct {void *board; uint32_t base;} node[3];
} R5UsbWindows;
static MemTxResult r5_usb_access(void *opaque,hwaddr off,uint64_t *v,unsigned size,bool put)
{
    typeof(((R5UsbWindows *)NULL)->node[0]) *port=opaque;
    R5UsbWindows *h=port->board;
    R5Disconnected *s=&h->bus;
    uint32_t a=port->base+off,value=put?*v:0;
    uint64_t now=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
    bool ok=put?r5_usb_put(s,a,size,value,now):r5_usb_get(s,a,size,&value,now);
    if(!put)*v=value;
    if(!ok){
        if(++h->rejected<=4)fprintf(stderr,"\nR5_USB_REJECT addr=%x sz=%u write=%u\n",a,size,put);
        return MEMTX_DECODE_ERROR;
    }
    unsigned count=++h->accesses;
    bool trace=getenv("R5_CABLE_LOG")!=NULL;
    if((trace&&(count<260||(count&(count-1))==0))||
       (count<1024&&(a==R5_U31||a==R5_OTG+0xc120||a==R5_TCA+0x14||a==R5_OTG+0xc704))){
       fprintf(stderr,"\nR5_PORT n=%u %c phys=%x size=%u value=%x init=%u/%u ack=%u reset=%u\n",
               count,put?'W':'R',0xf1080000u+a,size,value,s->phy_start,s->phy_done,s->tca_acks,s->softreset);
    }
    return MEMTX_OK;
}
static MemTxResult r5_usb_read(void *o,hwaddr a,uint64_t *v,unsigned z,MemTxAttrs attrs)
{return r5_usb_access(o,a,v,z,false);}
static MemTxResult r5_usb_write(void *o,hwaddr a,uint64_t v,unsigned z,MemTxAttrs attrs)
{return r5_usb_access(o,a,&v,z,true);}
static const MemoryRegionOps r5_usb_ops={
    .read_with_attrs=r5_usb_read,.write_with_attrs=r5_usb_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=4},
    .impl={.min_access_size=1,.max_access_size=4},
};
static void r5_usb_wire(Object *owner,MemoryRegion *sysmem)
{
    R5UsbWindows *h=g_new0(R5UsbWindows,1);
    const uint32_t base[]={R5_SS,R5_CR,R5_OTG};
    const uint32_t size[]={0x1000,0x1c000,0x11000};
    const char *const name[]={"r5-ss","r5-phy-cr","r5-otg"};
    r5_usb_default(&h->bus);
    for(unsigned i=0;i<3;i++){
        h->node[i].board=h;
        h->node[i].base=base[i];
        memory_region_init_io(&h->io[i],owner,&r5_usb_ops,&h->node[i],name[i],size[i]);
        memory_region_add_subregion_overlap(sysmem,0xf1080000u+base[i],&h->io[i],5);
    }
    fprintf(stderr,"\nR5_PORTS offline=1 vbus=0 host=0 irq=0 transfer=0\n");
}
