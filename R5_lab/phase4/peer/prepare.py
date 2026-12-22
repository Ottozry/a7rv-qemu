"""Build a signed-off RAM lab profile from the archived 'origin' inputs, offline."""
from pathlib import Path
import sys, stat, json, struct, re
HERE=Path(__file__).resolve().parent
MENU=HERE.parent/'menu'
sys.path.insert(0,str(HERE.parent))
sys.path.insert(0,str(MENU))
from build_guest import guest_items, Item, build, digest, check
from profile_counts import exports, LIB
from peer_profiles import BRIDGES, ALL_FILES, USB_POWER, VENDOR_INIT

def include_usb(items):
    """Reinstate four complete originals omitted by the early RAM image."""
    fw=HERE.parents[2]/'固件解包_A7R5_4.00'
    meta=fw/'fs'/'nflasha15_manifest.json'
    check((digest(meta.read_bytes())+'  fs/nflasha15_manifest.json') in
          (fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines(),meta)
    rows={m['path']:m for m in json.loads(meta.read_bytes())['entries_meta']}
    for name in USB_POWER:
        rel='/kmod/'+name+'.ko'
        info=rows[rel]
        data=(fw/'fs'/'nflasha15'/rel[1:]).read_bytes()
        check(info['kind']=='file' and info['size']==len(data) and digest(data)==info['sha256'],rel)
        check('usr'+rel not in items,rel+' already included')
        items['usr'+rel]=Item(int(info['mode'],8),data,info['uid'],info['gid'])

def probes():
    dest=HERE/'out'
    dest.mkdir(exist_ok=True)
    # Offsets only describe the local 4.00 image. Match a relocated copy at runtime.
    # AArch64 receiver and return events are observed *before* their instruction.
    uf='libupdaterufp.so'
    osal='libosal_uipc.so'
    entry=next((off,n) for s,off,n in exports(uf) if s=='udtr_ufp_exit')
    check(entry==(0x35c4,240),'unexpected lifecycle code layout')
    data={lib:(LIB/lib).read_bytes() for lib in (uf,osal)}
    plan=[
        ('begin',uf,0x35c4,4),('local_result',uf,0x35e0,2),
        ('command',uf,0x1928,4),('source',uf,0x1320,3),
        ('send',uf,0x1390,3),('sent',uf,0x1984,2),
        ('receive',uf,0x13c0,3),('received',uf,0x19c0,2),
        ('command_match',uf,0x19e0,2),('status_ok',uf,0x19ec,1),
        ('released',uf,0x19f0,2),('close_result',uf,0x35ec,3),
        ('free_queue',uf,0x3654,1),('end',uf,0x36b0,1),
    ]
    for label,fun in [('wait_api','osal_rcv_msg_tmo'),('send_api','osal_snd_msg'),
                      ('sync_api','osal_snd_sync_msg')]:
        pos=next(o for s,o,n in exports(osal) if s==fun)
        plan.append((label,osal,pos,2))
    rows=[]
    for name,lib,off,n in plan:
        code=struct.unpack_from('<'+'I'*n,data[lib],off)
        rows.append('{"%s",0x%x,%d,%d,{%s}},'%(name,off,lib==osal,n,','.join(hex(x) for x in code)))
    (dest/'events.h').write_text('\n'.join(rows)+'\n',encoding='ascii')
    (dest/'libraries.json').write_text(json.dumps({k:digest(v) for k,v in data.items()},indent=2)+'\n')
    print('Prepared',len(plan),'passive trace sites')

def prepare(name):
    from peer_profiles import BLOCKS
    if name in BLOCKS:raise ValueError('use media/pack.py for whole disks')
    check(re.fullmatch(r'[a-z][a-z0-9_]{0,31}',name),name)
    baseline=json.loads((MENU/'runs/origin/guest.json').read_bytes())['build']
    items,extras=guest_items('clean')
    def add(src,target,mode=0o644):
        data=src.read_bytes()
        check(len(data)>0,src)
        items[target]=Item(stat.S_IFREG|mode,data)
        extras[target]=digest(data)
    for src,dst,mode in [
        ('tasks/out/tasks','tasks',0o755),('lcd/out/panel-check','panel-check',0o755),
        ('cp/groups.sh','groups.sh',0o644),
        ('cp/caller/out/sony_virtual_cp_transport.ko','sony_virtual_cp_transport.ko',0o644)]:
        add(MENU/src,'simulation/'+dst,mode)
    script=(MENU/'build/origin.init').read_bytes()
    check(digest(script)==baseline['init_sha256'] and extras==baseline['devices'],'origin inputs')
    from peer_profiles import MODES,GPIOS,OSD,SCREENS,DIALS,FIELD_TESTS,IMAGERS,OPTICS,LINKS,NATIVE,BODY
    requested=name
    name=MODES.get(requested,name)
    bridge=name in BRIDGES
    volume=name in ('factory',) or bridge
    pool=name in ('pool',) or volume
    display=name in ('display',) or pool
    bus=name in ('bus',) or display
    diagnose=name in ('waits',) or bus
    device=name in ('capture',) or diagnose
    each=name in ('each',) or device
    if volume:
        from factory import image
        fat,version=image()
        if 'setting/updater' not in items:
            items['setting/updater']=Item(stat.S_IFDIR|0o755,b'')
        for target,data in [('simulation/model.fat',fat),('setting/updater/dat4',version)]:
            check(target not in items,'unexpected preexisting '+target)
            items[target]=Item(stat.S_IFREG|0o444,data)
            extras[target]=digest(data)
        volume_exe='volume-vendor' if requested in VENDOR_INIT and requested!='nativeinit' else 'volume'
        add(HERE/'out'/volume_exe,'simulation/volume',0o755)
        mark=b'echo R5_SERVICES'
        check(script.count(mark)==1,mark)
        script=script.replace(mark,b'/simulation/volume || { echo "R5_VOLUME_STOP rc=$?"; echo R5_TEST_END; idle; }\n'+mark)
    if device:
        module=name if bridge else 'pool' if pool else 'display' if display else 'devices'
        if requested in DIALS:
            module='sensor' if requested in IMAGERS else 'adc'
            if requested in ('vram','vdata'):module='vram'
            if requested in ('vpeer','vactive','station')+NATIVE:module=requested
            if requested in BODY:module='body'
            old=b'load_module /usr/kmod/input.ko\n'
            check(script.count(old)==1,'ADC module')
            script=script.replace(old,b'load_module /usr/kmod/input.ko have_adc=1\n')
        add(HERE/'out'/(module+'.ko'),'simulation/sony_virtual_cp_transport.ko')
        if pool:
            mark=b'load_module /simulation/sony_virtual_cp_transport.ko'
            if requested in ('vram','vdata','vpeer','vactive','station')+NATIVE:
                report=b"busybox cat /proc/interrupts | busybox sed 's/^/R5_IRQ_LIST /'\n"
                route=b'''irq_path=/proc/irq/198/smp_affinity
if [ -w "$irq_path" ]; then
    echo R5_PCI_AFFINITY before=$(busybox cat "$irq_path")
    echo 4 > "$irq_path" || fail virtual_pci_irq
    echo R5_PCI_AFFINITY after=$(busybox cat "$irq_path")
else
    echo R5_PCI_AFFINITY unavailable
fi
'''
                script=script.replace(mark+b'\n',report+route+mark+b'\n'+report)
            check(script.count(mark)==1,'typed device')
            script=script.replace(mark,b'busybox grep -q "memrsv=0x00100000@0x41e000000:uc" /proc/cmdline || fail media_reservation\n'+mark)
        data=items['simulation/groups.sh'].data.replace(b'"$g" -le 32',b'"$g" -le 96')
        items['simulation/groups.sh']=Item(stat.S_IFREG|0o644,data)
        extras['simulation/groups.sh']=digest(data)
        script=script.replace(b'libupdaterufp|libIMDB',b'libmpr|libupdaterufp|libIMDB')
    if diagnose:
        add(HERE/'out/survey','simulation/survey',0o755)
        mark=b'echo R5_DISPLAY_OBSERVE'
        check(script.count(mark)==1,'waits')
        script=script.replace(mark,b'/simulation/survey "$' + b'{pr##*/}" || echo "R5_SURVEY_ERROR rc=$?"\n'+mark)
    if bus:
        add(HERE/'out/bus','simulation/bus',0o755)
        script=script.replace(b'echo R5_BOOTIN_BEGIN',b'( /simulation/bus ; echo "R5_BUS_EXIT rc=$?" ) &\necho R5_BOOTIN_BEGIN')
    ispower=name in ('cold','board','read') or each
    if ispower:
        power_exe='power-gpio' if requested in GPIOS else 'power-pad' if requested=='buttons' else 'power'
        if requested in SCREENS:power_exe='power-screen'
        if requested in DIALS:power_exe='power-dial'
        if requested=='memory':power_exe='power-memory'
        if requested in VENDOR_INIT and requested!='nativeinit':power_exe='power-vendor'
        if requested=='osmemory':power_exe='power-vendor-memory'
        add(HERE/'out'/power_exe,'simulation/power',0o755)
        when=b'load_module /usr/kmod/backup.ko Backup_load=1 Backup_save=0\n'
        check(script.count(when)==1,'backup setup')
        power=b'board' if each else name.encode()
        script=script.replace(when,when+b'/simulation/power '+power+
                              b' || { echo "R5_POWER_STOP rc=$?"; echo R5_TEST_END; idle; }\n')
    if bridge:
        if name in BRIDGES[13:]:
            script=script.replace(b'for delay in 2 4 8 15;',b'for delay in 2 4 8;')
            script=script.replace(b'if [ "$delay" = 4 ]; then',b'if [ "$delay" = 8 ]; then')
            if name in BRIDGES[16:]:
                mark=b'    busybox sleep "$delay"\n'
                check(script.count(mark)==1,'timing')
                script=script.replace(mark,mark+b'''    if [ "$delay" = 4 ]; then
        # Observational budget only. No injection or device timeout changes.
        for turn in 1 2 3 4 5 6 7 8 9 10 11 12; do
            IFS= read -r bins < /sys/kernel/debug/r5_cp_counts/groups || break
            [ "$bins" -lt 16 ] || break
            echo "R5_WAIT_STARTUP bins=$bins iteration=$turn"
            busybox sleep 2
        done
    fi
''')
        elif name in BRIDGES[2:]:
            script=script.replace(b'for delay in 2 4 8 15;',b'for delay in 2 4;')
    elif name in ('control','delayed','prompt') or ispower:
        add(HERE/('out/each' if each else 'out/peer'),'simulation/peer',0o755)
        mark=b'echo R5_BOOTIN_BEGIN'
        check(script.count(mark)==1,mark)
        mode=b'prompt' if ispower else name.encode()
        script=script.replace(mark,b'( /simulation/peer '+mode+b' ; echo "R5_PEER_EXIT rc=$?" ) &\n'+mark)
    elif name!='observe':
        raise ValueError(name)
    name=requested
    if name in ALL_FILES:
        include_usb(items)
    if name in ('usbdrivers',)+VENDOR_INIT:
        mark=b'load_module /usr/kmod/icdt.ko\n'
        check(script.count(mark)==1,'USB module position')
        script=script.replace(mark,mark+b'for name in usb_portMonitor usbg_sen usb_extcmd; do load_module /usr/kmod/$name.ko; done\n')
    if name in BODY:
        add(HERE/'out/osd-body','simulation/lens',0o755)
        mark=b'echo R5_BOOTIN_BEGIN'
        check(script.count(mark)==1,'lens notifications')
        script=script.replace(mark,b'( /simulation/lens ; echo "R5_LENS_EXIT rc=$?" ) &\n'+mark)
    if name in OSD and name not in NATIVE:
        panel='osd-'+name if name in FIELD_TESTS+OPTICS else 'osd'
        if name in LINKS:panel='osd-full'
        add(HERE/'out'/panel,'simulation/osd',0o755)
        mark=b'echo R5_BOOTIN_BEGIN'
        check(script.count(mark)==1,'virtual OSD')
        script=script.replace(mark,b'( /simulation/osd ; echo "R5_OSD_EXIT rc=$?" ) &\n'+mark)
    if name in ('card','readpad','buttons','slot')+GPIOS:
        mark=b'echo R5_BOOTIN_BEGIN'
        hw=b'''if [ -r /proc/udm/input ]; then
    echo table > /proc/udm/input
    busybox sed -n '1,32p' /proc/udm/input
fi
busybox ls /proc/udm | busybox grep -Ei 'input|adc|liro|gpio|keyboard|mcmn'
'''
        script=script.replace(mark,hw+mark)
        mark=b'    busybox sleep "$delay"\n'
        check(script.count(mark)==1,'key snapshot')
        script=script.replace(mark,mark+b'''    if [ -r /proc/udm/input ] && [ "$delay" = 8 ]; then
        echo adc > /proc/udm/input
        busybox sed -n '1,17p' /proc/udm/input
    fi
''')
    if name in ('card','slot','buttons')+GPIOS:
        mark=b'for name in kikilog upm grm_ma; do load_module /usr/kmod/$name.ko; done'
        check(script.count(mark)==1,'card driver')
        script=script.replace(mark,mark+b'''\nload_module /usr/kmod/mcmn_drv.ko
load_module /usr/kmod/mmc_drv.ko
busybox grep -E 'mmc|mcmn|udif' /proc/devices
''')
        if name!='card':
            script=script.replace(b'load_module /usr/kmod/mmc_drv.ko\n',b'')
    if name in ('buttons',)+GPIOS:
        script=script.replace(b'for delay in 2 4 8;',b'for delay in 2 4 8 10;')
    if name=='irqmon':
        mark=b'    busybox sleep "$delay"\n'
        check(script.count(mark)==1,'interrupts')
        script=script.replace(mark,mark+b'''    busybox grep -iE 'dma|ldec|^[ ]*(1[0-5][0-9]|22[0-9]):' /proc/interrupts | busybox sed 's/^/R5_LINES /'
''')
    if name in ('station',)+NATIVE:
        start=b'for delay in 2 4 8 10; do\n'
        check(script.count(start)==1,'start of periodic diagnostics')
        script=script.split(start)[0]+(HERE/'pcie/observe.sh').read_bytes()+b'\n'
    if name in VENDOR_INIT:
        from initboard import board_scripts
        script=board_scripts(script,items,extras,Item,digest,name)
    items['init']=Item(stat.S_IFREG|0o755,script)
    out=HERE/'build'
    out.mkdir(exist_ok=True)
    raw=build.encode(items)
    build.verify(raw,items)
    info=dict(profile=name,sha256=digest(raw),size=len(raw),init_sha256=digest(script),devices=extras)
    if name=='observe':
        check(info['sha256']==baseline['sha256'],'observation RAM image differs')
    (out/(name+'.init')).write_bytes(script)
    if name in VENDOR_INIT:
        sub=out/(name+'.board')
        sub.mkdir(exist_ok=True)
        for f,it in items.items():
            if f.startswith('simulation/board/'):(sub/Path(f).name).write_bytes(it.data)
    (out/(name+'.cpio')).write_bytes(raw)
    (out/(name+'.json')).write_text(json.dumps(info,indent=2)+'\n')
    print(name,info['sha256'])

if __name__=='__main__':
    probes()
    for name in sys.argv[1:]:
        prepare(name)
