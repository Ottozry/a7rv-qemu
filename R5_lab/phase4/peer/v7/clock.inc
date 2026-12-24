/* SPDX-License-Identifier: GPL-2.0-only
 * Local CP timers. See the camera drivers at 005d64ec .. 005d670c.
 * The channel-2 clock setting is approximated as 1 tick/us. */
#include "qemu/timer.h"
#include "hw/core/irq.h"
typedef struct {
    MemoryRegion mmio;
    QEMUTimer *compare;
    qemu_irq line;
    uint32_t ctrl, stat, target, base;
    int64_t start;
} R5CPClock;
static uint32_t cp_ticks(R5CPClock *d)
{
    return d->base + ((d->ctrl & 0x1000) ?
            (qemu_clock_get_us(QEMU_CLOCK_VIRTUAL) - d->start) : 0);
}
static void cp_timer_update(R5CPClock *d)
{
    qemu_set_irq(d->line, (d->ctrl & 0x100) && (d->stat & 1));
    if ((d->ctrl & 0x1100) == 0x1100 && !(d->stat & 1)) {
        uint32_t delta = d->target - cp_ticks(d);
        timer_mod(d->compare, qemu_clock_get_us(QEMU_CLOCK_VIRTUAL) +
                  ((int32_t)delta > 0 ? delta : 1));
    } else {
        timer_del(d->compare);
    }
}
static void cp_timer_fire(void *opaque)
{
    R5CPClock *d = opaque;
    d->stat |= 1;
    cp_timer_update(d);
}
static uint64_t cp_timer_read(void *opaque, hwaddr off, unsigned size)
{
    R5CPClock *d = opaque;
    switch (off) {
    case 0: return d->ctrl;
    case 4: return d->stat;
    case 8: return d->target;
    case 12: return cp_ticks(d);
    default: return 0;
    }
}
static void cp_timer_write(void *opaque, hwaddr off, uint64_t value, unsigned size)
{
    R5CPClock *d = opaque;
    switch (off) {
    case 0:
        d->base = cp_ticks(d);
        d->start = qemu_clock_get_us(QEMU_CLOCK_VIRTUAL);
        d->ctrl = value;
        break;
    case 4: d->stat &= ~value; break;
    case 8: d->target = value; break;
    case 16:
        d->start = qemu_clock_get_us(QEMU_CLOCK_VIRTUAL);
        d->base = value;
        break;
    default: return;
    }
    cp_timer_update(d);
}
static const MemoryRegionOps cp_timer_ops = {
    .read = cp_timer_read, .write = cp_timer_write, .endianness = DEVICE_LITTLE_ENDIAN
};
static void r5_cp_clock(MachineState *m, DeviceState *dist, int id)
{
    R5CPClock *d = g_new0(R5CPClock,1);
    d->line = qdev_get_gpio_in(dist,0x19d + id - 32);
    d->compare = timer_new_us(QEMU_CLOCK_VIRTUAL,cp_timer_fire,d);
    memory_region_init_io(&d->mmio,OBJECT(m),&cp_timer_ops,d,"cpclock",4096);
    memory_region_add_subregion(get_system_memory(),0xf1042000 + id*4096,&d->mmio);
}
