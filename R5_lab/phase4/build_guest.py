"""Assemble RAM-only A7R V lab profiles with the same 4.00 inputs."""
from pathlib import Path
import json,sys,stat
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'rootfs'))
import build,services
from build import Item,digest,check
from profiles import PROFILES, COUNTERS, WITH_CP, WITH_PTY, FILTER, FOLLOW, HAL, SIMPLE
OUT=ROOT/'build'
def guest_items(name):
    check(name in PROFILES,name)
    cp=name in WITH_CP
    hci=name in WITH_PTY
    items=services.guest_files('property')
    included={}
    def add(src,filename,executable=False):
        data=(ROOT/src).read_bytes()
        check(filename not in items and data,filename)
        items[filename]=Item(stat.S_IFREG|(0o755 if executable else 0o644),data)
        included[filename]=digest(data)
    def sh(path):
        return (ROOT/path).read_text(encoding='utf-8').strip().encode()+b'\n'
    script=items['init'].data
    def insert(before,text):
        nonlocal script
        check(script.count(before)==1,before)
        script=script.replace(before,text+b'\n'+before)
    items['simulation']=Item(stat.S_IFDIR|0o755)
    insert(b'echo R5_BOOTIN_BEGIN',sh('status.sh'))
    insert(b'    echo "R5_SAMPLE',b'    r5_probe sample')
    script=script.replace(b'*[Mm]enu*|*App*',b'*[Mm]enu*|*BT*|*Bluet*|*BLE*|*App*')
    if cp:
        mod='sony_virtual_cp_transport.ko'
        add(('cp/counters/out/' if name in COUNTERS else 'cp/out/')+mod,'simulation/'+mod)
        seq=b'for name in osal_utm osal_uipc utimer; do load_module /usr/kmod/$name.ko; done'
        check(script.count(seq)==1,'Unexpected driver order')
        script=script.replace(seq,b'''load_module /usr/kmod/osal_utm.ko
load_module /usr/kmod/osal_uipc.ko
load_module /simulation/sony_virtual_cp_transport.ko
busybox grep '^sony_virtual_cp_transport ' /proc/modules || fail cp_transport
load_module /usr/kmod/utimer.ko''')
    if hci:
        for bin in ('virtual-hci','hci-check'):
            src='virtual-rome' if name=='rome' and bin=='virtual-hci' else bin
            add('bt/out/'+src,'simulation/'+bin,True)
        attach=sh('bt/attach.sh')
        if name in FILTER:
            if name!='native' and name not in FOLLOW:attach=attach.replace(b'    busybox ln -s',sh('bt/hold-pts.sh')+b'    busybox ln -s')
            insert(b'    echo "R5_OBS_END',sh('bt/tty-state.sh'))
        insert(b'# Read only. All device nodes',attach+b'[ -L /dev/ttyAMA3 ] || fail attach')
        insert(b'    echo "R5_OBS_END',sh('bt/observe.sh'))
    if name=='wcn':
        insert(b'# Read only. All device nodes',sh('bt/filter.sh')+sh('bt/observe.sh')+b'echo R5_TEST_END\nidle\n')
    if name in FOLLOW:
        add('bt/out/hal-stock','simulation/hal-stock',True)
        insert(b'# Read only. All device nodes',sh('bt/prepare.sh')+sh('bt/combined.sh')+
               sh('bt/hold-pts.sh').replace(b'r5_hold_pts || return 22',b'r5_hold_pts || fail pts')+
               b'busybox ln -sfn "$r5_hci_uart" /dev/ttyAMA3 || fail pty_link')
    if name in FILTER and name not in SIMPLE:
        insert(b'# Read only. All device nodes',sh('bt/filter.sh'))
    if name=='isolate':
        insert(b'echo R5_BOOTIN_BEGIN',sh('panel-probe.sh'))
    if name=='cold':
        script=script.replace(b'/simulation/hal-stock --init --lazy\necho "R5_STOCK_INIT_EXIT rc=$?"',b'echo R5_PREFLIGHT_OMITTED')
    if name=='no_config':
        # Negative control. Only the fresh file generated in this boot is set aside.
        insert(b'echo R5_PREFLIGHT_BEGIN',b'[ ! -e /tmp_bt/bt_conf.cnf ] || fail preexisting')
        insert(b'echo R5_PREFLIGHT_END',b'''[ -f /tmp_bt/bt_conf.cnf ] || fail missing_config
busybox mv /tmp_bt/bt_conf.cnf /tmp_bt/r5-held.cnf || fail move
echo R5_VOLATILE_CONFIG_HELD''')
    if name in HAL or name in ('timing','ui4'):
        insert(b'echo R5_BOOTIN_BEGIN',sh('bt/prepare.sh'))
    if name in ('power','vnet','osal','rome'):
        exe='hal-'+('osal' if name=='rome' else name)
        add('bt/out/'+exe,'simulation/'+exe,True)
        insert(b'echo R5_BOOTIN_BEGIN',sh('bt/power.sh').replace(b'hal-power',exe.encode()))
    if name=='hal':
        add('bt/out/hal-check','simulation/hal-check',True)
        insert(b'echo R5_BOOTIN_BEGIN',b'/simulation/hal-check\necho "R5_HAL_RC=$?"\nr5_probe after_hal\necho R5_TEST_END\nidle')
    if name=='trial':
        add('bt/out/hal-init','simulation/hal-init',True)
        insert(b'echo R5_BOOTIN_BEGIN',sh('bt/trial.sh'))
    if name=='input' or name in COUNTERS:
        insert(b'for name in ioexp',b'load_module /usr/kmod/input.ko')
        insert(b'    echo "R5_OBS_END',sh('display/input.sh'))
    if name in COUNTERS:
        insert(b'load_module /usr/kmod/osal_utm.ko' if cp else b'for name in osal_utm',
               b'load_module /kmod/dma330.ko phy_inst_area=0x4102E4000')
    if name in COUNTERS and cp:
        insert(b'echo R5_LOCAL_BT_PROPERTY_BEGIN',b'busybox mount -t debugfs -o ro none /sys/kernel/debug\n'+sh('cp/counters/sample.sh')+b'r5_cp_counters setup')
        insert(b'    echo "R5_OBSERVE',b'    r5_cp_counters "$1"')
        insert(b'    r5_probe sample',b'    r5_cp_counters before_sample')
    if name in ('stock','lazy'):
        add('bt/out/hal-stock','simulation/hal-stock',True)
        flag=b'--obj' if name=='stock' else b'--lazy'
        insert(b'echo R5_BOOTIN_BEGIN',b'/simulation/hal-stock --init '+flag+
               b'\necho "R5_STOCK_INIT_EXIT rc=$?"\nr5_probe after_init\necho R5_TEST_END\nidle')
    if name=='timing' or (name in FOLLOW and name not in SIMPLE):
        insert(b'    /usr/bin/bootin.elf &',b'    export LD_DEBUG=files LD_DEBUG_OUTPUT=/tmp/r5-ld')
        insert(b'    echo "R5_OBS_END',sh('bt/ld-report.sh'))
    if name in FOLLOW and name not in SIMPLE:
        insert(b'    echo "R5_OBS_END',b'''    for file in /tmp/r5-ld.*; do
        [ -f "$file" ] || continue
        busybox grep -E '(libbluetoothdefault|libbt-vendor)\\.so' "$file" | busybox sed -n '1,4p'
    done
    r5_cp_counters end_of_probe''')
        # Give the sampler time to collect an intact record after verbose console output.
        script=script.replace(b'for delay in 1 4 10 20 25;',b'for delay in 1 4 3 4 5 10 20;')
    if name=='watch' or name in SIMPLE:
        insert(b'                for task in',sh('display/handles.sh'))
        insert(b'                    case "$thread" in',sh('display/thread.sh'))
        script=script.replace(b'for delay in 1 4 3 4 5 10 20;',b'for delay in 1 5 10 15 30;')
    if name in SIMPLE:
        insert(b'                    case "$thread" in',sh('display/runtime.sh'))
        script=script.replace(b'for delay in 1 4 10 20 25;',b'for delay in 1 5 10 15 30;')
    items['init']=Item(stat.S_IFREG|0o755,script)
    return items,included

def prepare(name,expected=None):
    items,included=guest_items(name)
    script=items['init'].data
    OUT.mkdir(exist_ok=True)
    raw=build.encode(items)
    build.verify(raw,items)
    info={'profile':name,'sha256':digest(raw),'size':len(raw),'init_sha256':digest(script),'devices':included}
    if expected is not None:
        check(info==expected,'Rebuilt image differs from the frozen experiment. Review inputs before booting.')
    (OUT/(name+'.init')).write_bytes(script)
    (OUT/(name+'.cpio')).write_bytes(raw)
    (OUT/(name+'.json')).write_text(json.dumps(info,indent=2)+'\n')
    print(name,info['size'],info['sha256'])
if __name__=='__main__':prepare(sys.argv[1])
