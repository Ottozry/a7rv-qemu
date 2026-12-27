/* SPDX-License-Identifier: GPL-2.0-only
 * ARM GICv2 topology based on the A7C II CP boot experiments, see v0.7.md.
 * Private machine only. No AP MMIO passthrough. */
#include "hw/intc/arm_gic.h"
#include "hw/char/pl011.h"
#include "chardev/char.h"
#include "hw/core/sysbus.h"
#include "hw/core/qdev-properties.h"
#include "target/arm/cpu-qom.h"
#include "target/arm/gtimer.h"
#include "qapi/error.h"
#include "../v7/clock.inc"
#include "sys.inc"
#include "link.inc"
#include "bus.inc"
#include "counter.inc"
static void r5_cp_devices(MachineState *m)
{
    DeviceState *dist = qdev_new(TYPE_ARM_GIC);
    SysBusDevice *bus = SYS_BUS_DEVICE(dist);
    unsigned count = m->smp.cpus;
    qdev_prop_set_uint32(dist,"num-cpu",count);
    qdev_prop_set_uint32(dist,"num-irq",512);
    qdev_prop_set_uint32(dist,"revision",2);
    qdev_prop_set_bit(dist,"has-security-extensions",true);
    sysbus_realize_and_unref(bus,&error_fatal);
    sysbus_mmio_map(bus,0,0xf13a1000);
    sysbus_mmio_map(bus,1,0xf13a2000);
    R5System9 *scu=r5_cp_system(m,dist);
    r5_cp_bus(m,dist,scu);
    r5_cp_counter(m,dist);
    r5_cp_link(m,dist);
    pl011_create(0xf1000000,NULL,qemu_chr_find("cp7uart"));
    for (int ch=0; ch<9; ++ch) r5_cp_clock(m,dist,ch);
    for (unsigned i=0; i<count; ++i) {
        DeviceState *c=DEVICE(qemu_get_cpu(i));
        sysbus_connect_irq(bus,i,qdev_get_gpio_in(c,ARM_CPU_IRQ));
        sysbus_connect_irq(bus,i+count,qdev_get_gpio_in(c,ARM_CPU_FIQ));
        qdev_connect_gpio_out(c,GTIMER_SEC,qdev_get_gpio_in(dist,480+32*i+30));
    }
}
