/* SPDX-License-Identifier: GPL-2.0-only
 * Control buses on the R5 CP. Five I2C bases and IRQs from 0x1164f90
 * and 0x1164fa4, FIFO probe at 0xbb646e. A7C II DMA topology is a
 * working hypothesis until observed by the R5 driver. Unpopulated
 * I2C devices NACK. No successful transfers are synthesized here. */
#include "hw/i2c/designware_i2c.h"
#include "hw/dma/pl080.h"
typedef struct {
    MemoryRegion bar;
    AddressSpace as;
    unsigned bank;
    R5System9 *ctl;
    PL080State *pl;
    qemu_irq pins[8];
} Periph9;
static bool powered9(Periph9 *w)
{
    unsigned k=w->bank;
    if(k<5)return (w->ctl->clock[5]&(1u<<(18+k)))&&!(w->ctl->reset[5]&(1u<<(24+k)));
    if(k<7)return !(w->ctl->reset[3]&(1u<<(14+k-5)));
    return true;
}
static MemTxResult ctrl_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    Periph9 *w=o;
    if(!powered9(w)||n>4||(a&(n-1))||(w->bank<5 && (n!=4||a>=256)))return MEMTX_ERROR;
    *v=0;
    return address_space_read(&w->as,a,attrs,v,n);
}
static MemTxResult ctrl_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    Periph9 *w=o;
    if(!powered9(w)||n>4||(a&(n-1))||(w->bank<5 && (n!=4||a>=256)))return MEMTX_ERROR;
    return address_space_write(&w->as,a,attrs,&v,n);
}
static const MemoryRegionOps ctrl_ops9={
    .read_with_attrs=ctrl_read9, .write_with_attrs=ctrl_write9, .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=4},.impl={.min_access_size=1,.max_access_size=4}
};
static void pl_irq9(void *opaque,int pin,int state)
{
    Periph9 *w=opaque;
    unsigned active=(w->pl->tc_int&w->pl->tc_mask)|(w->pl->err_int&w->pl->err_mask);
    for(int i=0;i<8;i++)qemu_set_irq(w->pins[i],(active>>i)&1);
}
static void r5_cp_bus(MachineState *m,DeviceState *dist,R5System9 *s)
{
    for(unsigned k=0;k<9;k++){
        Periph9 *w=g_new0(Periph9,1);
        w->bank=k;w->ctl=s;
        DeviceState *dev=qdev_new(k<5?TYPE_DESIGNWARE_I2C:k<7?"pl330":TYPE_PL080);
        SysBusDevice *b=SYS_BUS_DEVICE(dev);
        if(k<5)s->tw[k]=dev;
        else{
            if(k<7){
                s->dma[k-5]=dev;
                qdev_prop_set_uint8(dev,"num_events",8);
                qdev_prop_set_uint8(dev,"num_periph_req",32);
            }
            object_property_set_link(OBJECT(dev),k<7?"memory":"downstream",OBJECT(get_system_memory()),&error_fatal);
        }
        sysbus_realize_and_unref(b,&error_fatal);
        if(k<5)sysbus_connect_irq(b,0,qdev_get_gpio_in(dist,429+k-32));
        else if(k<7){
            unsigned base=312+33*(k-5);
            sysbus_connect_irq(b,0,qdev_get_gpio_in(dist,base));
            for(unsigned i=0;i<8;i++)sysbus_connect_irq(b,1+i,qdev_get_gpio_in(dist,base+i-32));
        }else{
            w->pl=PL080(dev);
            for(unsigned i=0;i<8;i++)w->pins[i]=qdev_get_gpio_in(dist,378+8*(k-7)+i-32);
            sysbus_connect_irq(b,0,qemu_allocate_irq(pl_irq9,w,0));
        }
        address_space_init(&w->as,sysbus_mmio_get_region(b,0),"cp-controller");
        memory_region_init_io(&w->bar,OBJECT(m),&ctrl_ops9,w,"r5-cp-control",4096);
        hwaddr addr=k<5?0xf1012000+k*4096:0xf1056000+(k-5)*4096;
        memory_region_add_subregion(get_system_memory(),addr,&w->bar);
    }
}
