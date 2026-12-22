"""Audit the offline Sony 4.00 OS desktop, stock init and hardware models.

Existing records only. --publish writes a local evidence JSON and selected
captured screens. This verifier never starts a guest.
"""
import argparse
import hashlib
import json
import mmap
import re
from functools import lru_cache
from pathlib import Path

import check_body as body
import liro, stock, verify, camera
from stock import check, digest, HERE
from verify import path, lines, read
from peer_profiles import OS, USB_POWER, BLOCKS
from pcie import check as base
from pcie.usb import usb_tree

OUT=HERE/'proof'
BOARD=HERE/'out/qemu-r5-ports'
TRACE=base.dt_read
NOHAL='r5_261222_131619_8b2c02'
NAMES=HERE/'os-sessions.json'
SELECTED=(
    '/kmod/devno.ko','/kmod/dma330.ko',
    '/usr/kmod/pci_ep_cp.ko','/usr/kmod/pcieatu.ko','/usr/kmod/ldec.ko',
    '/usr/kmod/osal_utm.ko','/usr/kmod/osal_uipc.ko',
    '/simulation/sony_virtual_cp_transport.ko')+tuple('/usr/kmod/'+m+'.ko' for m in
    'utimer backup osal_ulogio input ioexp indctr udate stream stream2 dmm icdt '
    'usb_portMonitor usbg_sen usb_extcmd kikilog upm grm_ma compass mcmn_drv '
    'nvme-core nvme ms_drv mmc_drv codec_drv'.split())
BOARD_FILES='insmod_drv1 setup_nflash setup_rootfs fstab fstab.ext insmod_drv2 setup_console'.split()
BOOT_FILES=['sbin/init','sbin/init2']+['sbin/initrc/'+p for p in BOARD_FILES+['setup_shielding','setup_cpuset_CPU3']]
SKIP={'/kmod/crypt-emmc.ko','/kmod/emmc.ko'}
SOURCE=stock.FW/'tar/0800_appli/setting/cxd90057.dtb'
PROBE_TRACE='portprobe'

def req_index(text,tags,label):
    pos=0
    for tag in tags:
        p=text.find(tag,pos)
        check(p>=0,label+' missing '+tag)
        pos=p+len(tag)

@lru_cache(None)
def inputs(profile):
    if profile in BLOCKS:
        from media.check import inputs as check_mounts
        raw=base.audit(profile)
        return check_mounts(profile,raw,inputs(raw['base']))
    check(profile in ('os400','osmemory'),profile)
    v=base.audit(profile)
    check((v['stock_files'],v['stock_links'],v['stock_elf'])==(969,156,567)
        and v['omitted_usb_power_modules']==[] and v['desktop']==digest(BOARD),'OS tree')
    p=HERE/'build'/(profile+'.cpio')
    expected={'init',*BOOT_FILES,*('simulation/board/'+s for s in BOARD_FILES)}
    data={}
    with p.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as blob:
        for name,mode,uid,gid,pos,length in stock.newc(blob):
            if name in expected:data[name]=blob[pos:pos+length]
    check(set(data)==expected,'init archive')
    hashes={n:hashlib.sha256(data[n]).hexdigest()for n in BOOT_FILES}
    for name,h in hashes.items():
        check(h==digest(stock.FW/'fs/nflasha7'/name),name+' original')
    check(data['init']==p.with_suffix('.init').read_bytes(),'trampoline')
    for f in BOARD_FILES:
        check(data['simulation/board/'+f]==(p.with_suffix('.board')/f).read_bytes(),f+' adapter')
    trampoline=data['init'].decode('ascii')
    second=data['simulation/board/insmod_drv2'].decode('ascii')
    ctl=data['sbin/init2'].decode('ascii')
    first=data['sbin/init'].decode('ascii')
    check('exec /sbin/init\n' in trampoline and '/sbin/init2\n' in first and
          'busybox mount -o bind /sbin/initrc /simulation/sony' in trampoline and
          'busybox mount -o bind /simulation/board/$leaf /sbin/initrc/$leaf' in trampoline,
          'PID 1')
    for fn in ['sbin/init','sbin/init2']:
        check(('/'+fn+' ')not in trampoline,'do not overlay '+fn)
    req_index(ctl,['mount -a -T $FSTAB','setup_shielding','insmod_drv2','/usr/bin/bootin.elf &',
                   'setup_console'],'stock init2')
    check(all(b'/usr/bin/bootin.elf' not in data[x] for x in expected if x=='init' or x.startswith('simulation/')),
        'second-stage launch must remain in original init2')
    check('Backup_load=1 Backup_save=0' in second and '/simulation/hal-stock --init --lazy' in second and
        'loader' not in second and 'R5_PREFLIGHT_END' in second,'nonpersistent HAL setup')
    requested=[]
    for i in (1,2):
        group='insmod_drv'+str(i)
        check('. /simulation/sony/'+group in data['simulation/board/'+group].decode('ascii'),group+' source')
        requested+=re.findall(r'^insmod (\S+)',data['sbin/initrc/'+group].decode('ascii'),re.M)
    def exists(s):
        return (stock.FW/'fs'/('nflasha15' if s.startswith('/usr/') else 'nflasha7')/'kmod'/Path(s).name).exists()
    missing=[r for r in requested if not exists(r)]
    actual=[x if x!='/usr/kmod/pcie-if.ko' else '/simulation/sony_virtual_cp_transport.ko'
            for x in requested if x not in SKIP and x not in missing]
    check(actual==list(SELECTED),'stock load order')
    return dict(**v,stock_boot=hashes,bindings=BOARD_FILES,stock_module_requests=requested,
                absent_from_firmware=missing,unattached_media=sorted(SKIP),load_order=actual,
                principal_loader='sbin/init2',entry=digest(p.with_suffix('.init')))

def controllers(n,j,t,d):
    boot=j['command'][j['command'].index('-append')+1]
    check('initcall_blacklist' not in boot and 'blacklisted' not in t and
          j['stock_controllers']==['wdt','ddrc','usb'] and j['excluded_controllers']==[],n+' initcalls')
    dt=TRACE((d/'guest.dtb').read_bytes())
    source=TRACE(SOURCE.read_bytes())
    board={k:v for k,v in dt.items() if k=='/r5-syscon' or k.startswith('/r5-syscon/')}
    meta={}
    usb_tree(board,source,'full',meta)
    check(j['usb_tree']==meta['usb_tree'] and all(dt[k]==board[k]for k in j['usb_tree']['paths']),n+' USB DT')
    done=re.findall(r'R5_DDR_DONE unit=(\d) lane=(\d) mode=(\w+) cmd=(\w+) n=(\d)',t)
    want=[(str(u),str(l),'0',hex(0x2800011+(l<<8))[2:],str(l+1))for u in range(4)for l in range(2)]
    check(done==want and 'R5_DDR_REJECT' not in t and 'ERROR:DDR' not in t,n+' DDR completion')
    req_index(t,['R5_PORTS offline=1 vbus=0 host=0 irq=0 transfer=0',
          'W phys=f1080020 size=4 value=100000 init=1/0',
          'R phys=f1080020 size=4 value=140000 init=1/1','check_cr_sram_init_done SRAM_INIT_DONE',
          'cr_para_sel_done SRAM_EXT_LD_DONE','dwc3 f10c0000.usb: device init',
          'dwc3 f10c0000.usb: USB probe time','sony_usb_init: CXD4132'],n+' controller')
    check(all(f not in t for f in ['R5_USB_REJECT','dwc3-of-cxd: probe of','timed out to wait for SRAM',
            'R5_LAB_FAILED','R5_POWER_STOP','R5_VOLUME_STOP','R5_UNEXPECTED_INIT','R5_HAL_REFUSE']),n+' devices')
    return dict(completed=len(done),usb_probe=True,blacklisted=[],usb_attached=False)

def launch(n,j,t):
    v=inputs(j['peer_profile'])
    check(j['build']['init_sha256']==v['entry'],n+' init image')
    extra={}
    if j['peer_profile'] in BLOCKS:
        from media.check import launch as check_mounts
        pairs,extra=check_mounts(n,j,t,v,req_index)
    else:
        check(j['build']['devices']['simulation/power']==digest(HERE/'out'/(
              'power-vendor-memory' if j['peer_profile']=='osmemory' else 'power-vendor')),n+' board')
        check(j['build']['devices']['simulation/volume']==digest(HERE/'out/volume-vendor'),n+' RAM label')
        pairs=re.findall(r'R5_INIT_CHAIN first=/sbin/init pid=1 second=/sbin/init2 pid=(\d+) caller=(\d+)',t)
        for label in BOARD_FILES:check(' /sbin/initrc/'+label+' rootfs ' in t,n+' '+label)
    check(len(pairs)==2 and pairs[0][0]==pairs[1][0] and pairs[0][1]!=pairs[1][1],n+' init chain')
    pid=pairs[0][0]
    # printk can run straight into the end of a shell line. Derive the PID
    # from /proc, where the slash and application name bound the digits.
    # Independently require both spawn messages, status and parent below.
    jobs=set(re.findall(r'R5_APP_TASK /proc/(\d+) bootin\.elf',t))
    check(len(jobs)==1,n+' init2 job')
    job=next(iter(jobs))
    if 'R5_BOOT_PARENT init='+pid+' job='+job not in t:
        raise ValueError(n+' parent and /proc differ')
    if re.search(r'R5_BOOT_PARENT init='+pid+' job='+job+r'\d',t):
        check('R5_LINEAGE Pid:\t'+job+'\n' in t and 'R5_LINEAGE PPid:\t'+pid+'\n' in t and
              'R5_DESC bootin.elf Pid:\t'+job+'\n' in t and
              'R5_DESC bootin.elf PPid:\t'+pid+'\n' in t,n+' interleaved PID')
    req_index(t,['R5_STOCK_INIT pid=1','R5_PID1 pid=1 name=init','R5_PID2 pid='+pid+' name=init2',
          'R5_IN_MEMORY_VOLUMES','R5_VOLUME_TEST ro=1 model=1 region=1 version=1 unmount=0 setting_version=1',
          'R5_POWER_VERIFIED profile=board','R5_LOCAL_BT_PROPERTY_SOCKET','R5_HCI_LOOP_OK source=lab-only',
          'R5_PREFLIGHT_BEGIN','R5_HAL_INIT rc=0 enable_called=0','R5_HAL_CLOSE rc=0','R5_STOCK_INIT_EXIT rc=0',
          'R5_PRESENT /tmp_bt/bt_conf.cnf','R5_BOOTIN_BEGIN','R5_BOOTIN_SPAWN pid='+job,
          'R5_BOOT_PARENT init='+pid+' job='+job],n+' process sequence')
    modules=re.findall(r'R5_MODULE_RESULT (\S+) rc=0',t)
    check(modules==v['load_order'],n+' module order')
    check(('R5_LINEAGE PPid:\t'+pid in t or 'R5_DESC bootin.elf PPid:\t'+pid in t)
          and ('R5_LINEAGE Pid:\t'+job in t or 'R5_DESC bootin.elf Pid:\t'+job in t)
          and 'R5_APP_TASK /proc/'+job+' bootin.elf' in t,n+' bootin lineage')
    ims=set(re.findall(r'R5_APP_TASK /proc/(\d+) im\.elf',t))
    check(len(ims)==1,n+' im process')
    observed=sorted(set(re.findall(r'R5_DYNAMIC ([a-zA-Z0-9_]+) \d+ ',t)))
    return dict(sbin_init=1,sbin_init2=int(pid),bootin=int(job),bootin_parent=int(pid),
                image_process=int(next(iter(ims))),observed_parent_init='R5_DESC im.elf PPid:\t1' in t,
                loaded=len(modules),boot_sample_modules=observed,all_power_sampled=set(USB_POWER)<=set(observed),
                bt_runtime_config=True,bt_radio_enabled=False,**extra)

def machine(n,short=False):
    d=path(n)
    j,t=base.history(n)
    check(j['peer_profile'] in OS and j['stream'],n+' OS')
    x=body.vm(n,boot_only=short)
    x.update(controllers=controllers(n,j,t,d),launch=launch(n,j,t))
    check(not x['liro']['missing_ap_digest'] and not x['liro']['differs_from_last_draw'],n+' AP/CP')
    return x
def baseline(name):
    d=path(name)
    j=read(d/'guest.json')
    check(j['log_sha256']==digest(d/'guest.log') and j['dtb']==digest(d/'guest.dtb'),name+' capture')
    return j,lines(d/'guest.log')

def history(positive):
    records={}
    for n in ('allprobe','dualctl','otgcore','otgfull','allroot','modroot','portprobe',
              'vendorlaunch','pairtrial','vendoros','firstcard',NOHAL,positive):
        j,t=baseline(n)
        check(j['kernel']==inputs('os400')['kernel'] and j['av_camera']==inputs('os400')['av_camera'],
              n+' same vendor inputs')
        records[n]=(j,t)
    both=records['allprobe'][1]
    check(both.count('ddrc_wrmodereg:timeout')==8 and
          'PC is at usb_otg_control_register_core+' in both and
          'Entering exception monitor' in both,'missing board controls')
    old=records['otgfull'][1]
    check('timed out to wait for SRAM_INIT_DONE' in old and
          'dwc3-of-cxd: probe of f1080000.usbs failed with error -110' in old,'missing USB PHY')
    good,active=records[PROBE_TRACE]
    controllers(PROBE_TRACE,good,active,path(PROBE_TRACE))
    initcalls={}
    for name in ('__udif_init_udif_wdt','__udif_init_udif_ddrc','sony_usb_init',
                 'dwc3_of_simple_driver_init','__udif_init_udif_pcie','__udif_init_pcidma'):
        m=re.search(r'initcall __boottime_'+name+r'\+0x0/0x\w+ returned 0 after (\d+) usecs',active)
        check(m,name+' initcall')
        initcalls[name]=int(m[1])
    for name in USB_POWER:
        check(re.search(r'initcall init_module\+\S+ \['+name+r'\] returned 0 after ',active),name+' load')
    for n in ('dualctl','otgcore','otgfull','allroot','modroot',PROBE_TRACE,'vendoros','firstcard'):
        j,t=base.history(n)
        r=liro.receipts(path(n),lines(path(n)/'gpe.log'))
        check(any(row['frame'].startswith(camera.PHOTO_FULL['cn']) for row in r),n+' captured via PCI')
        check(not j['observations']['exception'],n+' control boot')
    bad,badt=records[NOHAL]
    ok,okt=records[positive]
    for k in ('emulator_sha256','key_profile','stock_controllers','counter_hz','remote_display','pci_snapshot'):
        check(bad[k]==ok[k],'HAL control '+k)
    # Only the staged init2 loader differs. The wrapper also confirms the
    # virtual UART link after HAL exits. The ramdisk length can change.
    def without_size(n):
        dt=TRACE((path(n)/'guest.dtb').read_bytes())
        del dt['/chosen']['linux,initrd-end']
        return dt
    check(without_size(NOHAL)==without_size(positive),'HAL DT')
    name='simulation/board/insmod_drv2'
    d=path(NOHAL)/'boot-inputs'
    check(read(d/'os400.json')==bad['build'],'failure input metadata')
    before=lines(d/'os400.board/insmod_drv2')
    after=lines(HERE/'build/os400.board/insmod_drv2')
    check(after[:after.index('echo R5_PREFLIGHT_BEGIN')]+after[after.index('r5_old_tty='):]==before,
          'HAL difference')
    for j,root in ((bad,d),(ok,HERE/'build')):
        check(j['build']['devices'][name]==digest(root/'os400.board/insmod_drv2'),'HAL loader digest')
    check([k for k,v in bad['build']['devices'].items()if ok['build']['devices'].get(k)!=v]==[name] and
          ok['build']['init_sha256']==bad['build']['init_sha256'],'HAL controls')
    check('R5_HCI_LOOP_OK' in badt and 'R5_LOCAL_BT_PROPERTY_SOCKET' in badt and
          'R5_PRESENT /tmp_bt/bt_stack.conf' in badt and 'R5_PRESENT /tmp_bt/bt_conf.cnf' not in badt and
          'R5_PREFLIGHT_BEGIN' not in badt and 'program: im.elf(AppFw)' in badt and
          bad['observations']['exception_module']=='libBTUtils.so' and
          'R5_PRESENT /tmp_bt/bt_conf.cnf' in okt and not ok['observations']['exception'],'BT startup')
    return dict(initcall_us=initcalls,hal_control=[NOHAL,positive],
          samples={n:dict(boot=j['ramfs'],board=j['emulator_sha256'],log=j['log_sha256'],
              ddr_errors=t.count('ddrc_wrmodereg:timeout'),ddr_ok=t.count('R5_DDR_DONE'),
              phy_detected='dwc3 f10c0000.usb: device init' in t,exception=j['observations']['exception'],
              modules=j['observations']['modules_ok'],bt_config='R5_PRESENT /tmp_bt/bt_conf.cnf' in t,
              liro=lines(path(n)/'gpe.log').count('LAYER n='))for n,(j,t)in records.items()})

def current(folder,short=False):
    d=path(folder)
    j=read(d/'guest.json')
    result=machine(folder,short)
    print('PASS',folder,j['peer_profile'],json.dumps(result['launch'],ensure_ascii=False))
    print('PASS',result['input']['presses'],'keys',result['liro']['transfers'],'display writes')
    return result

def screens(n,lang,publish,prefix='os'):
    x=base.screens(n,lang,False)
    if publish:
        for frame in x['frames']:
            raw=(HERE/frame['source']).read_bytes()
            f=prefix+('-cn' if lang=='cn' else '-pages')+'/%02d'%frame['page']
            check(verify.export(raw,f,True)==frame['sha256'],f)
    return x

def modes(n,publish,prefix='os'):
    m=verify.rotary(False,n)
    if publish:
        for tag,row in m['screens'].items():
            raw=(path(n)/'detents'/(tag+'.raw')).read_bytes()
            check(verify.export(raw,prefix+'-dials/'+tag,True)==row['sha256'],tag)
    return m

PRESETS={'os':('os400','osmemory'),'vol':('volumes','volmemory'),
         'cam':('camera','recall'),'bus':('dualboard','dualrecall')}
def series(names,publish,prefix='os'):
    default,recall=PRESETS[prefix]
    cn=names['cn']
    zh=names['zh']
    starts=names['starts']
    memory=names['memory']
    reset=names['restart']
    views=names['windows']
    area=names['area']
    dial=names['dial']
    idle=names['idle']
    check((len(starts),len(memory),len(reset),set(views))==(6,3,2,{'cn','en'}),'full boot set')
    runs=[*views.values(),cn,zh,*starts,*memory,*reset,area,dial,idle]
    check(len(set(runs))==len(runs),'separate OS boots')
    normal=inputs(default)
    extra=inputs(recall)
    check(normal['programs']==extra['programs']==base.audit('body')['programs'],'same vendor programs')
    ctrl=history(read(NAMES)['windows']['cn'] if prefix!='os' else views['cn'])
    sessions={n:machine(n,n in starts+reset[:1]) for n in runs}
    for n,x in sessions.items():
        check(x['profile']==(recall if n==memory[1]else default),n+' boot profile')
        if n in (cn,zh):check(x['liro']['displayed_samples']==57,n+' all pages by PCI')
    count=lambda key:sum(x['liro'][key] for x in sessions.values())
    totals=dict(desktop_boots=len(runs),keys=sum(x['input']['presses'] for x in sessions.values()),
                pci_writes=count('transfers'),pci_bytes=count('bytes'),missing_ap=count('missing_ap_digest'),
                not_latest=count('differs_from_last_draw'),pcie_stalls=sum(x['checks']['stalls'] for x in sessions.values()),
                all_power_seen=sum(x['launch']['all_power_sampled'] for x in sessions.values()))
    check(totals['all_power_seen']>=2,'no module observation')
    report=dict(profile=default,stock=normal,memory_inputs=extra,controls=ctrl,sessions=sessions,totals=totals,
           boot_inputs=base.seed(),windows={lang:body.window(n,lang,publish,prefix)for lang,n in views.items()},
           starts=[base.start(n)for n in starts],memory=body.memory(publish,memory,default,recall,prefix+'-memory'),
           cn=screens(cn,'cn',publish,prefix),zh=screens(zh,'zh',publish,prefix),
           area=base.full_proof.dynamic(publish,verify.export,area,prefix+'-area'),
           rotary=modes(dial,publish,prefix),
           idle=dict(session=idle,seconds=verify.idle_check(idle)),
           restart=verify.restart_check(reset,prefix+'-restart.png',publish))
    if prefix=='bus':
        from transport.check import aggregate
        from wait_proof import verify as wait_experiments
        report['transport']=aggregate(sessions)
        report['appfw_controls']=wait_experiments()
        report['release']='v0.4'
        check(len(report['rotary']['positions'])==15 and len(runs)==18 and
              all(len(report[k]['frames'])==57 for k in ('cn','zh')),'release test coverage')
        check(len({read(path(n)/'guest.json')['emulator_sha256']for n in runs})==1,'mixed emulators')
    if publish:
        tmp=OUT/(prefix+'.json.tmp')
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        tmp.replace(OUT/(prefix+'.json'))
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--publish',action='store_true')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--firmware',action='store_const',const='vol',dest='preset',help='factory pivot')
    mode.add_argument('--camera',action='store_const',const='cam',dest='preset',help='factory filesystem tables')
    mode.add_argument('--bus',action='store_const',const='bus',dest='preset',help='original PCI communication driver')
    p.set_defaults(preset='os')
    p.add_argument('--session',help='inspect a saved desktop session')
    p.add_argument('--boot-only',action='store_true',help='inspect a session stopped at language selection')
    p.add_argument('--inputs',action='store_true',help='verify current archives, no historical sessions needed')
    args=p.parse_args()
    if args.inputs:
        for name in PRESETS[args.preset]:
            x=inputs(name)
            print('PASS',name,x['stock_files'],x['stock_elf'],x['stock_links'],x['ramfs'])
    elif args.session:
        if not re.fullmatch(r'r5_\d{6}_\d{6}_[a-f0-9]{6}',args.session):p.error('unknown session form')
        current(args.session,args.boot_only)
    else:
        rpt=series(read(HERE/(args.preset+'-sessions.json')),args.publish,args.preset)
        print('PASS',rpt['totals'])
        if 'transport' in rpt:
            t=rpt['transport']
            print('PASS',rpt['release'],'requests',t['accepted'],'command 4',t['command4'],
                  'replies',t['replies'],'pending',t['pending'],'rejected',t['rejected'],'DMA',t['dma'])
        print('PASS original scripts, module order',len(rpt['stock']['load_order']),
              'files',rpt['stock']['stock_files'],'links',rpt['stock']['stock_links'])
        print('PASS',len(rpt['cn']['frames']),len(rpt['zh']['frames']),'dial',len(rpt['rotary']['positions']),
              'restart, APS-C recall, idle wake',rpt['idle']['seconds'])
        print('PASS language seconds',[s['language_s']for s in rpt['starts']])
if __name__=='__main__':main()
