"""Run the two stock /sbin/init scripts. Supply the virtual board as
temporary bind mounts in this guest. Preserve all files in the archive.
"""
import stat
from peer_profiles import EXTRA_DRIVERS,OS

def board_scripts(stock,items,extras,Item,digest,which):
    def add(path,data,mode=0o444):
        if isinstance(data,str):data=data.encode('ascii')
        if path in items:raise ValueError('board collision '+path)
        extras[path]=digest(data)
        items[path]=Item(stat.S_IFREG|mode,data)
    root='sbin/initrc/'
    for name in ('sbin/init','sbin/init2',root+'insmod_drv1',root+'insmod_drv2'):
        if not items[name].data.startswith((b'#!/bin/busybox sh',b'insmod ',b'DMMCFG_')):
            raise ValueError('wrong startup script '+name)
    if b'/usr/bin/bootin.elf &' not in items['sbin/init2'].data:raise ValueError('no original launch')
    if b'/sbin/init2\n' not in items['sbin/init'].data:raise ValueError('no second stage')
    def part(a,b):
        lo=stock.index(a.encode('ascii'))
        hi=stock.index(b.encode('ascii'),lo+1)
        return stock[lo:hi].decode('ascii')

    items['simulation/sony']=Item(stat.S_IFDIR|0o755,b'')
    items['simulation/board']=Item(stat.S_IFDIR|0o755,b'')
    base=part('idle() {','echo R5_LAB_BEGIN')
    # The normal shell and original startup script execute in PID 1.
    # The first 2 modules concern virtual devno and PL330. There is no
    # physical eMMC or host volume. The root is already unpacked in RAM.
    first=base+part('echo R5_LAB_BEGIN','# Only used').replace(
        '/bin/busybox mount -t proc proc /proc || fail mount_proc\n','')+part('load_module()', 'load_module /kmod/devno.ko')+r'''
echo "R5_PID1 pid=$$ argv=$(busybox tr '\000' ' ' < /proc/1/cmdline)"
insmod() {
    case "$1" in
        /kmod/devno.ko|/kmod/dma330.ko) load_module "$@";;
        *) echo "R5_ABSENT $1";;
    esac
}
. /simulation/sony/insmod_drv1
unset -f insmod
'''
    # init2 uses the real mount -a -T and the original cpuset setup.
    # The physical flash layout is replaced by guest RAM mount points.
    fstab=''.join('/'+x+' /'+x+' none bind 0 0\n' for x in
                  ('setting','usr','tmp','system','lens','cp','cert','log'))
    fstab+='devpts /dev/pts devpts defaults 0 0\ntmpfs /tmp_bt tmpfs defaults 0 0\n'
    fstab_ext='/tmp /etc none bind 0 0\n/tmp /var none bind 0 0\n'
    modules='pcieatu ldec osal_utm osal_uipc utimer osal_ulogio ioexp indctr udate stream stream2 dmm icdt usb_portMonitor usbg_sen usb_extcmd kikilog upm grm_ma mcmn_drv'.split()
    if which in EXTRA_DRIVERS:
        modules+=['compass','nvme-core','nvme','codec_drv']
        if which!='ioinit':modules+=['pci_ep_cp','ms_drv']
        if which not in ('ioinit','slotinit'):modules+=['mmc_drv']
        for x in modules:
            if 'usr/kmod/'+x+'.ko' not in items:raise ValueError(x+' absent')
    allowed='|'.join('/usr/kmod/'+x+'.ko' for x in modules)
    irq=part('busybox cat /proc/interrupts','load_module /usr/kmod/utimer.ko')
    second=base+r'''
echo "R5_PID2 pid=$$ argv=$(busybox tr '\000' ' ' < /proc/$$/cmdline)"
busybox cat /proc/mounts
echo R5_IN_MEMORY_VOLUMES
busybox mkdir -p /tmp/images /log/qemu /dev/shm
busybox mount -t tmpfs tmpfs /dev/shm || fail shm
'''+part('/simulation/volume ||','load_module /kmod/devno.ko')+r'''
insmod() {
    case "$1" in
        /usr/kmod/pcie-if.ko)
'''+irq+r'''
            ;;
        /usr/kmod/backup.ko)
            load_module "$1" Backup_load=1 Backup_save=0
            /simulation/power board || fail "power_rc=$?"
            ;;
        /usr/kmod/input.ko) load_module "$1" have_adc=1;;
        '''+allowed+r''') load_module "$@";;
        *) echo "R5_ABSENT $1";;
    esac
}
. /simulation/sony/insmod_drv2
unset -f insmod
'''+part('busybox grep -E \'mmc|mcmn','echo R5_BOOTIN_BEGIN').replace(
        'busybox mount -t debugfs -o ro none /sys/kernel/debug\n','')
    second+='echo R5_BOOTIN_BEGIN\n'
    if which in OS:
        # Ask the stock HAL to create fresh runtime config, with no RF
        # interface. Do not launch the diagnostic dynamic-linker checks.
        second=second[:second.index('for so in libhardware.so')]+second[second.index('echo R5_PREFLIGHT_BEGIN'):]
    if which in EXTRA_DRIVERS:
        second=second.replace('echo "R5_MODULE_RESULT $1 rc=$?"','''status=$?
    echo "R5_MODULE_RESULT $1 rc=$status"
    [ "$status" = 0 ] || fail "$1"
    ''')
        console_extra='''busybox grep -E '^(pci_ep_cp|nvme|compass|codec_drv|ms_drv|mmc_drv|usbg_|usb_|liro )' /proc/modules | busybox sed 's/^/R5_DYNAMIC /'
'''
    if '/usr/bin/bootin.elf' in second:raise ValueError('only /sbin/init2 should start the application')
    console=r'''
# The stock second stage started bootin.elf as its most recent job.
r5_boot_job=$!
echo "R5_BOOTIN_SPAWN pid=$r5_boot_job"
if [ -r "/proc/$r5_boot_job/status" ]; then
    echo "R5_BOOT_PARENT init=$$ job=$r5_boot_job"
    busybox grep -E '^(Name|Pid|PPid):' "/proc/$r5_boot_job/status" | busybox sed 's/^/R5_LINEAGE /'
fi
'''+stock[stock.index(b'# Low-overhead snapshots'):].decode('ascii')
    if which in EXTRA_DRIVERS:
        console=console.replace('r5_cp_counters final',console_extra+'r5_cp_counters final')
    if which in OS:
        console=console.replace('echo "R5_BOOTIN_SPAWN', '''for t in 1 2; do
    IFS= read -r r5_comm 2>/dev/null < /proc/$r5_boot_job/comm || break
    [ "$r5_comm" = bootin.elf ] && break
    busybox sleep 1
done
echo "R5_BOOTIN_SPAWN''')
        console=console.replace('echo "R5_APP_TASK $pr $app"',
            '''echo "R5_APP_TASK $pr $app"
            busybox grep -E '^(Name|Pid|PPid):' "$pr/status" | busybox sed "s/^/R5_DESC $app /"''')
    if which!='nativeinit':
        first=first.replace(r"""argv=$(busybox tr '\000' ' ' < /proc/1/cmdline)""","name=$(busybox cat /proc/1/comm)")
        second=second.replace(r"""argv=$(busybox tr '\000' ' ' < /proc/$$/cmdline)""","name=$(busybox cat /proc/$$/comm)")
    for name,data in [('insmod_drv1',first),('insmod_drv2',second),
                      ('setup_nflash','echo R5_VOLATILE_BOARD\n'),('setup_rootfs','echo R5_RAM_ROOT\n'),
                      ('fstab',fstab),('fstab.ext',fstab_ext),('setup_console',console)]:
        if not items[root+name].data:raise ValueError('missing board mount '+name)
        add('simulation/board/'+name,data)
    return (r'''#!/bin/busybox sh
# This guest-only trampoline installs the alternate virtual board configuration.
export PATH=/bin:/sbin
export LC_ALL=C
'''+base+r'''
busybox mount -t devtmpfs devtmpfs /dev || fail dev
busybox mount -o bind /sbin/initrc /simulation/sony || fail board_source
for leaf in insmod_drv1 setup_nflash setup_rootfs fstab fstab.ext insmod_drv2 setup_console; do
    busybox mount -o bind /simulation/board/$leaf /sbin/initrc/$leaf || fail "$leaf"
done
echo "R5_STOCK_INIT pid=$$"
exec /sbin/init
''').encode('ascii')
