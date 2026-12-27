/* SPDX-License-Identifier: GPL-2.0-only
 * Auxiliary ARMv7-A in the CP image subsystem. The stock CP does the
 * copy (b1b862) and clock enable / reset release (b25e34). The local
 * core resets at its architectural vector. No generic loader, prefilled
 * guest registers, injected messages, or calls into the local program.
 * Core type and oscillator are functional approximations.
 */
#include "target/arm/arm-powerctl.h"
#define LOCAL_AFF_B UINT64_C(0x100)
typedef struct LocalArmB LocalArmB;
typedef struct {
    LocalArmB *chip;
    MemoryRegion port;
    unsigned reg;
} LocalGateB;
struct LocalArmB {
    MemoryRegion root,view[10];
    LocalGateB gate[2];
    R5System9 *scu;
    DeviceState *cpu,*gic;
    unsigned slots;
    bool live;
};
static void local_alias_b(LocalArmB *s,MachineState *m,const char *name,
                          MemoryRegion *map,uint64_t dst,MemoryRegion *back,uint64_t src,uint64_t n)
{
    g_assert(s->slots<G_N_ELEMENTS(s->view));
    MemoryRegion *r=&s->view[s->slots++];
    memory_region_init_alias(r,OBJECT(m),name,back,src,n);
    memory_region_add_subregion(map,dst,r);
}
static MemTxResult local_gate_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs at)
{
    LocalGateB *g=o;
    return sys_read9(g->chip->scu,g->reg+a,v,n,at);
}
static MemTxResult local_gate_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs at)
{
    LocalGateB *g=o;
    LocalArmB *s=g->chip;
    MemTxResult status=sys_write9(s->scu,g->reg+a,v,n,at);
    if(status!=MEMTX_OK)return status;
    bool run=(s->scu->clock[3]&1) && !(s->scu->reset[3]&1);
    if(s->live!=run){
        int rc=run?arm_set_cpu_on_and_reset(LOCAL_AFF_B):arm_set_cpu_off(LOCAL_AFF_B);
        fprintf(stderr,"R5CP9 AUX power=%u reg=%x clk=%x rst=%x rc=%d time=%"PRId64"\n",
                run,(unsigned)(g->reg+a),s->scu->clock[3],s->scu->reset[3],rc,now9());
        if(rc!=QEMU_ARM_POWERCTL_RET_SUCCESS)return MEMTX_ERROR;
        s->live=run;
    }
    return MEMTX_OK;
}
BUS9(local_gate_ops_b,local_gate_read_b,local_gate_write_b);
/* 4.00 local ARM 74dc..76b4. Two counters. +0 enables a divider
 * and bit 12 gates counting. +04 strobes reset. Only +0c is read as
 * elapsed ticks (7654). 7498 uses half the common F48300e0 ticks to
 * measure the offset, so derive the input from that same clock.
 * No call into the guest, no interrupt or synthetic job result. */
typedef struct {
    MemoryRegion bar;
    Counter9 *epoch;
    uint32_t ctrl,latched;
    uint64_t since;
} LocalTickB;
static uint32_t local_value_b(LocalTickB *s)
{
    uint64_t t=cycles9(s->epoch);
    return s->latched+((s->ctrl&0x1000) && t>=s->since?
                      (t-s->since)/((s->ctrl&7)+1):0);
}
static MemTxResult local_tick_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs at)
{
    LocalTickB *s=o;
    if(n!=4)return MEMTX_ERROR;
    if(!a)*v=s->ctrl;
    else if(a==4)*v=0;
    else if(a==12)*v=local_value_b(s);
    else return MEMTX_ERROR;
    return MEMTX_OK;
}
static MemTxResult local_tick_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs at)
{
    LocalTickB *s=o;
    if(n!=4)return MEMTX_ERROR;
    if(!a && !(v&~0x1137u)){
        s->latched=local_value_b(s);
        s->since=cycles9(s->epoch);
        s->ctrl=v;
    }else if(a==4 && !(v&~0x11u)){
        s->latched=0;s->since=cycles9(s->epoch);
    }else return MEMTX_ERROR;
    return MEMTX_OK;
}
BUS9(local_tick_ops_b,local_tick_read_b,local_tick_write_b);
/* AUX status and clock programming used by 77f8..7998. The control
 * bus alone does not generate any processing results or interrupts. */
typedef struct { MemoryRegion regs; uint32_t x[0xa04/4]; } ZLocalB;
static MemTxResult zlocal_rd_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs at)
{
    ZLocalB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if((a>=0x800 && a<=0x824) || a==0x904 || a==0x908 || a==0x914 || a==0x918 || a==0xa00){
        *v=s->x[a/4];return MEMTX_OK;
    }
    return MEMTX_ERROR;
}
static MemTxResult zlocal_wr_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs at)
{
    ZLocalB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    uint32_t *x=s->x+a/4;
    if(a>=0x800 && a<=0x824){
        if(a&4)x[-1]&=~v;
        else *x|=v;
    }else if(a==0x904 || a==0x914)*x&=~v;
    else if(a==0x908 || a==0x918 || a==0xa00)*x=v;
    else return MEMTX_ERROR;
    return MEMTX_OK;
}
BUS9(zlocal_ops_b,zlocal_rd_b,zlocal_wr_b);
static void r5_local_arm_b(MachineState *m,R5System9 *scu,SysBusDevice *cp_gic,Counter9 *epoch)
{
    LocalArmB *s=g_new0(LocalArmB,1);
    MemoryRegion *board=get_system_memory(),*local=&s->root;
    s->scu=scu;
    memory_region_init(local,OBJECT(m),"r5-aux-private",UINT64_C(1)<<32);
    /* Program + exception stack, command RAM, separate ZPD buffers.
     * QEMU aliases of the same RAMBlocks. Never copy via the host. */
    local_alias_b(s,m,"aux-code",local,0,board,0xf8000000,0x18000);
    local_alias_b(s,m,"aux-shared",local,0xf8100000,board,0xf8100000,0x20000);
    local_alias_b(s,m,"aux-zpd",local,0xf8200000,board,0xf8200000,0x240000);
    local_alias_b(s,m,"aux-count",local,0xf4830000,board,0xf4830000,0x10000);
    local_alias_b(s,m,"aux-pre",local,0xf5800000,board,0xf5800000,0x1000);
    for(unsigned i=0;i<2;i++){
        LocalTickB *timer=g_new0(LocalTickB,1);
        timer->epoch=epoch;
        memory_region_init_io(&timer->bar,OBJECT(m),&local_tick_ops_b,timer,"aux-tick",16);
        memory_region_add_subregion(local,0xf13aa000u+(i<<12),&timer->bar);
    }
    s->cpu=qdev_new(ARM_CPU_TYPE_NAME("cortex-a7"));
    qdev_prop_set_uint64(s->cpu,"mp-affinity",LOCAL_AFF_B);
    object_property_set_bool(OBJECT(s->cpu),"start-powered-off",true,&error_abort);
    object_property_set_bool(OBJECT(s->cpu),"has_el3",false,&error_abort);
    object_property_set_bool(OBJECT(s->cpu),"has_el2",false,&error_abort);
    object_property_set_link(OBJECT(s->cpu),"memory",OBJECT(local),&error_abort);
    qdev_realize(s->cpu,NULL,&error_fatal);
    g_assert(CPU(s->cpu)->cpu_index==4);
    s->gic=qdev_new(TYPE_ARM_GIC);
    qdev_prop_set_uint32(s->gic,"first-cpu-index",4);
    qdev_prop_set_uint32(s->gic,"num-cpu",1);
    qdev_prop_set_uint32(s->gic,"num-irq",64);
    qdev_prop_set_uint32(s->gic,"revision",2);
    SysBusDevice *dev=SYS_BUS_DEVICE(s->gic);
    sysbus_realize_and_unref(dev,&error_fatal);
    memory_region_add_subregion(local,0xf13b1000,sysbus_mmio_get_region(dev,0));
    memory_region_add_subregion(local,0xf13b2000,sysbus_mmio_get_region(dev,1));
    sysbus_connect_irq(dev,0,qdev_get_gpio_in(s->cpu,ARM_CPU_IRQ));
    sysbus_connect_irq(dev,1,qdev_get_gpio_in(s->cpu,ARM_CPU_FIQ));
    /* GIC 32 -> 10cc -> 1174 reads status -> 11c0 clears port 1,
     * then queues local event 7. This input is shared with ZPD status. */
    capture_zpd_b->zpd_local=qdev_get_gpio_in(s->gic,32-32);
    /* Local 8ba8 installs the three handlers at 14d4..14f4.
     * DBGINST, DBGCMD and channel status are at 8f84..91ac. The
     * PL330 executes guest DMA instructions on the local bus only. */
    DeviceState *dma=qdev_new("pl330");
    SysBusDevice *dmactl=SYS_BUS_DEVICE(dma);
    qdev_prop_set_uint8(dma,"num_events",2);
    /* 8b74 issues DMAGO a2 (NS), 8c84 DMASEV 0/1. The 00be42f9
     * burst configuration uses 16-byte beats and 16 beats per write. */
    qdev_prop_set_uint32(dma,"num_chnls",2);
    qdev_prop_set_uint8(dma,"data_width",128);
    qdev_prop_set_uint32(dma,"INS",3);
    object_property_set_link(OBJECT(dma),"memory",OBJECT(local),&error_fatal);
    sysbus_realize_and_unref(dmactl,&error_fatal);
    memory_region_add_subregion(local,0xf13a8000,sysbus_mmio_get_region(dmactl,0));
    sysbus_connect_irq(dmactl,0,qdev_get_gpio_in(s->gic,46-32));
    sysbus_connect_irq(dmactl,1,qdev_get_gpio_in(s->gic,37-32));
    sysbus_connect_irq(dmactl,2,qdev_get_gpio_in(s->gic,38-32));
    ZLocalB *z=g_new0(ZLocalB,1);
    memory_region_init_io(&z->regs,OBJECT(m),&zlocal_ops_b,z,"aux-zpd-params",0xa04);
    memory_region_add_subregion(local,0xf5a02000,&z->regs);
    /* Only the SGIR word is accessible from the other cluster.
     * CP b26854, b26866; local 76e0, 7714, 7748. */
    local_alias_b(s,m,"aux-sgi-in",board,0xf13b1f00,sysbus_mmio_get_region(dev,0),0xf00,4);
    local_alias_b(s,m,"aux-sgi-out",local,0xf13a1f00,sysbus_mmio_get_region(cp_gic,0),0xf00,4);
    /* The ARM is held in reset until the original driver releases it. */
    scu->reset[3]|=1;
    for(unsigned i=0;i<2;i++){
        LocalGateB *g=&s->gate[i];g->chip=s;g->reg=i?0x330:0x30;
        memory_region_init_io(&g->port,OBJECT(m),&local_gate_ops_b,g,i?"aux-reset":"aux-clock",12);
        memory_region_add_subregion_overlap(board,0xf1388000u+g->reg,&g->port,2);
    }
}
