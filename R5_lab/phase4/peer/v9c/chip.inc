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
#include "../v9/sys.inc"
#include "../v9/link.inc"
#include "../v9/bus.inc"
#include "counter.inc"
#include "auxclock.inc"
#include "stride.inc"
#include "pins.inc"
#include "adc.inc"
#include "jpeg.inc"
#include "imager.inc"
#include "tracker.inc"
#include "slvs.inc"
#include "ports.inc"
#include "panel-cfg.inc"
#include "channel.inc"
#include "front.inc"
#include "system/address-spaces.h"
#include "rc.inc"
#include "mix.inc"
#include "prc.inc"
#include "idt.inc"
#include "raster.inc"
#include "tdl.inc"
#include "sio.inc"
#include "abb.inc"
#include "vfc.inc"
#include "seed.inc"
#include "tpu.inc"
#include "stats.inc"
#include "audio.inc"
#include "ospi.inc"
#include "dsi.inc"
#include "localram.inc"
#include "localarm.inc"
#include "hdmi.inc"
#include "sircs.inc"
#include "stp.inc"
#include "gpe.inc"
#include "vph.inc"
#include "ddr-ctl.inc"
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
    memports_c(m);
    Counter9 *epoch=r5_cp_counter(m,dist);
    r5_stride_b(m);
    r5_pins_b(m);
    r5_adc_b(m,dist,scu);
    r5_jpeg_b(m);
    r5_imager_b(m,dist);
    r5_tracker_b(m);
    SlvsB *links_b=r5_slvs_b(m);
    r5_ports_b(m);
    r5_panel_cfg_c(m);
    r5_mix_c(m,dist);
    r5_channel_b(m);
    r5_front_b(m,dist);
    r5_raster_b(m,dist,links_b);
    r5_idt_b(m);
    r5_rc_b(m,dist);
    r5_prc_c(m);
    r5_tdl_b(m);
    r5_sio_b(m,dist);
    AbbB *abb=r5_abb_b(m);
    r5_vfc_b(m,scu,dist,epoch,abb);
    r5_seed_b(m);
    r5_tpu_b(m,scu);
    r5_stats_b(m);
    r5_audio_b(m);
    r5_ospi_b(m);
    r5_dsi_b(m);
    r5_localram_b(m);
    r5_local_arm_b(m,scu,bus,epoch);
    r5_hdmi_b(m);
    r5_gir_b(m);
    r5_stp_b(m);
    r5_gpe_b(m,dist);
    r5_vph_b(m,dist);
    r5_cp_link(m,dist);
    pl011_create(0xf1000000,NULL,qemu_chr_find("cp7uart"));
    /* bb9884..bb99bc use the same timer bank up to channel 15.
     * e.g. bb9afe acknowledges index 11 on INTID 424. */
    for (int ch=0; ch<9; ++ch) r5_cp_clock(m,dist,ch);
    for (int ch=9; ch<16; ++ch) r5_auxclock_b(m,dist,ch);
    for (unsigned i=0; i<count; ++i) {
        DeviceState *c=DEVICE(qemu_get_cpu(i));
        sysbus_connect_irq(bus,i,qdev_get_gpio_in(c,ARM_CPU_IRQ));
        sysbus_connect_irq(bus,i+count,qdev_get_gpio_in(c,ARM_CPU_FIQ));
        qdev_connect_gpio_out(c,GTIMER_SEC,qdev_get_gpio_in(dist,480+32*i+30));
    }
}
