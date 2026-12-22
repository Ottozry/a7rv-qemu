"""Install only the open GPL timer model into the private QEMU build tree."""
from pathlib import Path
import hashlib
patch=Path(__file__).resolve().parents[1]/'reference/qemu-sony-native.patch'
assert hashlib.sha256(patch.read_bytes()).hexdigest()=='29a84ae7a23897af25279f3c438bef387a01d59137767e0362631d4c294f78f8'
text=patch.read_text()
source=text.split('+++ b/hw/timer/sony_hwtimer.c\n')[1].split('\n--- a/')[0].splitlines()[1:]
assert len(source)==157 and all(l.startswith('+') for l in source)
base=Path('/opt/r5/qemu-11.1.2')
timer=base/'hw/timer/sony_hwtimer.c'
code='\n'.join(l[1:] for l in source)+'\n'
if not timer.exists() or timer.read_text()!=code:
    timer.write_text(code)
meson=base/'hw/timer/meson.build'
rule="system_ss.add(when: 'CONFIG_ARM_VIRT', if_true: files('sony_hwtimer.c'))\n"
if rule not in meson.read_text():meson.write_text(meson.read_text()+'\n'+rule)
board=base/'hw/arm/virt.c'
snippet="""
    /* A7RV lab virtual timer bank. No physical device or firmware write. */
    if (g_getenv("R5_TIMER_BANK")) {
        for (unsigned channel = 0; channel < 4; channel++) {
            SysBusDevice *tm = SYS_BUS_DEVICE(qdev_new("sony-hwtimer"));
            sysbus_realize_and_unref(tm, &error_fatal);
            memory_region_add_subregion_overlap(sysmem, 0xf1042000 + channel * 4096,
                                                 sysbus_mmio_get_region(tm, 0), 1);
            sysbus_connect_irq(tm, 0, qdev_get_gpio_in(vms->gic, 200 + channel));
        }
    }
"""
anchor="    create_gic(vms, sysmem);\n"
data=board.read_text()
assert data.count(anchor)==1
if snippet not in data:board.write_text(data.replace(anchor,anchor+snippet))
print('timer device + 4 IRQs on the QEMU virt machine')
