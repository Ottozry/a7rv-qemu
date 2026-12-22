"""Run the unmodified 4.00 Linux Image on a temporary, offline virtual board."""
import hashlib,json,os,struct,sys,subprocess as sp,time
from pathlib import Path
from board import dt_read,pack
from evidence import findings
base=Path(__file__).resolve().parents[1]
os.chdir(base)
fw=Path('../固件解包_A7R5_4.00')
out=Path('boot/latest')
out.mkdir(exist_ok=True)
image=fw/'fs/nflasha3/vmlinux.bin'
q=Path('/opt/r5/qemu-11.1.2/build/qemu-system-aarch64')
timer=os.environ.get('R5_QEMU11')=='1'
q=str(q) if timer else '/usr/bin/qemu-system-aarch64'
if timer:os.environ['R5_TIMER_BANK']='1'
ver=sp.check_output([q,'--version'],text=True).splitlines()[0]
cpu='cortex-a35' if 'cortex-a35' in sp.check_output([q,'-cpu','help'],text=True) else 'cortex-a53'
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def firmware(p):
    h=digest(p)
    if (h+'  '+p.relative_to(fw).as_posix()) not in (fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
        raise RuntimeError('Unexpected firmware data: '+str(p))
    return h
def be(n):return struct.pack('>Q',n)
def make_board(t,sz,line):
    node=next(p for p in t.values() if p.get('device_type')==b'memory\0')
    node['reg']=be(0x400000000)+be(0x180000000)
    chosen=t['/chosen']
    chosen['bootargs']=line.encode()+b'\0'
    chosen['linux,initrd-start']=be(0x504000000)
    chosen['linux,initrd-end']=be(0x504000000+sz)
    # Adapt the Linux board description, never edit the Image.
    for name,phys,virt,size in [('gicd',0x8000000,0xf13a1000,4096),('gicc',0x8010000,0xf13a2000,4096),
        ('gpio',0xf101d000,0xf101d000,0x20000),('scu',0xf1388000,0xf1388000,8192),('timer',0xf1042000,0xf1042000,0x4000)]:
        t['/r5-'+name]={'device_type':b'iomap\0','phys':be(phys),'virt':be(0xffffffff00000000+virt),'size':be(size),'memtype':bytes.fromhex('00000001')}
    return pack(t)
def run(mode, *, experiment=None, menu=None):
    output=out
    if menu:
        if mode!='property' or not timer or experiment or not menu.name.isidentifier():
            raise ValueError('menu lab profile')
        experiment=menu.name
        output=menu.output
        output.mkdir(exist_ok=True,parents=True)
    elif experiment:
        sys.path.insert(0,str(base/'phase4'))
        from profiles import PROFILES
        if not timer or mode!='property' or experiment not in PROFILES:
            raise ValueError(experiment)
        output=Path('phase4/latest')/experiment
        output.mkdir(exist_ok=True,parents=True)
    if mode not in ('probe','full','app','init','services','camera','headless','dual','ui','menu','mounted','property'):raise ValueError(mode)
    four=mode in ('menu','mounted','property')
    cp=Path('rootfs/out/'+mode+'.cpio')
    tag=mode+('-timer' if timer else '-high')
    if experiment:
        cp=menu.archive if menu else Path('phase4/build')/(experiment+'.cpio')
        tag='guest'
    assert cp.stat().st_size<0x70000000
    dt=output/(tag+'.dtb')
    log=output/(tag+'.log')
    evidence={'emulator':ver,'cpu':cpu,'mode':mode,'kernel':firmware(image),'ramfs':digest(cp)}
    meta=cp.parent/'build.json' if mode in ('probe','full') else cp.with_suffix('.json')
    details=json.loads(meta.read_text())
    if 'archives' in details:details=details['archives'][cp.name]
    if details['sha256']!=evidence['ramfs']:raise RuntimeError('Rebuild the RAM image before launch')
    evidence['timer_bank']=timer
    kemco=fw/'tar/0800_appli/setting/kemco.txt'
    firmware(kemco)
    areas=[s for s in kemco.read_text().splitlines() if s.startswith('memrsv=') and ' ' not in s]
    # Unavailable hardware on the QEMU board. See the public a7c2-qemu board notes.
    absent=['udif_init_udif_'+dev for dev in ('hwtimer','wdt','fusb_otg','pcie','ddrc')]+['udif_init_pcidma','sony_usb_init']
    if timer:absent.remove('udif_init_udif_hwtimer')
    if four or mode in ('camera','headless','dual','ui'):absent.remove('udif_init_udif_fusb_otg')
    line='console=ttyAMA0 earlycon=pl011,0x09000000 loglevel=8 root=/dev/ram0 rw rdinit=/init init=/init panic=-1 '
    line+=' '.join(areas)+' initcall_blacklist='+','.join('__boottime___'+dev if dev!='sony_usb_init' else '__boottime_'+dev for dev in absent)
    if menu and hasattr(menu,'reserve'):
        line=menu.reserve(line,evidence)
    assert len(line)<2048
    machine='virt,gic-version=2,secure=off,dtb-randomness=off'
    args=[q,'-machine',machine,'-accel','tcg,thread=single','-cpu',cpu,'-m','4096','-smp','1','-nodefaults','-no-reboot','-display','none','-monitor','none','-serial','stdio','-nic','none','-kernel',str(image),'-append',line]
    if mode in ('dual','ui'):
        args[args.index('-smp')+1]='2'
    if four:
        args[args.index('-smp')+1]='4'
        args[args.index('tcg,thread=single')]='tcg,thread=multi'
    draft=output/'initial.dtb'
    d=args.copy()
    d[2]+=',dumpdtb='+str(draft)
    sp.run(d,check=True,stdin=sp.DEVNULL,timeout=18)
    tree=dt_read(draft.read_bytes())
    if menu: menu.board(tree,evidence)
    dt.write_bytes(make_board(tree,cp.stat().st_size,line))
    assert dt.stat().st_size<0x1e000
    args[args.index('4096')]='24576'
    args[2]+=',memory-backend=ddr'
    args+=['-object','memory-backend-ram,id=ddr,size=24G,reserve=off']
    for f,addr in ((dt,0x400002000),(image,0x400080000),(cp,0x504000000)):
        args+=['-device',f'loader,file={f},addr={addr:#x},force-raw=on']
    args+=['-device','loader,addr=0x400080000,cpu-num=0']
    if menu:
        menu.configure(args,evidence)
    evidence.update(dtb=digest(dt),command=args)
    if experiment:
        evidence['experiment']=experiment
        evidence['build']=details
    start=time.monotonic()
    with log.open('wb') as target:
        lifecycle=getattr(menu,'lifecycle',None)
        p=lifecycle.start(args,target) if lifecycle else sp.Popen(args,stdin=sp.DEVNULL,stdout=target,stderr=sp.STDOUT)
        try:
            limit=15 if mode in ('probe','full') else 110 if four else 65
            if experiment in ('watch','clean','no_bridge'):limit=160
            if menu:limit=menu.limit
            interactive=bool(menu and getattr(menu,'interactive',False))
            done=b'R5_LAB_READY' if mode in ('full','probe') else b'R5_APP_SNAPSHOT' if mode=='app' else b'R5_TEST_END'
            offset=0
            tail=b''
            while p.poll() is None and time.monotonic()-start<limit:
                time.sleep(.25)
                if log.stat().st_size>16000000:break
                if interactive and menu.stop_requested():
                    evidence['stop_requested']=True
                    break
                with log.open('rb') as src:
                    src.seek(offset)
                    block=tail+src.read()
                    offset=src.tell()
                    tail=block[-80:]
                if interactive and hasattr(menu,'progress'):
                    menu.progress(block,offset,time.monotonic()-start)
                if (not interactive and done in block) or any(t in block for t in (b'Kernel panic - not syncing',b'R5_LAB_FAILED',b'Entering exception monitor')):
                    time.sleep(4 if experiment in ('combined','cold') else .8 if experiment else .4)
                    break
        finally:
            if lifecycle:lifecycle.close()
            if p.poll() is None:p.terminate()
            try:p.wait(16 if menu else 3)
            except sp.TimeoutExpired:p.kill(); p.wait()
    data=log.read_text(errors='replace')
    evidence.update(seconds=round(time.monotonic()-start,2),exit_code=p.returncode,
        kernel_version=('Linux version 4.9.337-scel' in data),userspace=('R5_LAB_READY' in data and 'R5_LAB_PROC Linux version 4.9.337-scel' in data),panic='Kernel panic' in data,log_sha256=digest(log))
    results=findings(data)
    if menu and any(s in data for s in ('Internal error: Oops','Unable to handle kernel paging',
                                      'im.elf: lib_assert.cpp','assert at cons/')):
        results['exception']=True
    # Historical serial-only runs cannot positively identify pixels or input.
    if menu and hasattr(menu,'verify_display'):
        results.update(menu.verify_display(data,results))
    evidence['observations']=results
    log.with_suffix('.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2))
    print(ver,cpu,len(data),evidence['seconds'])
    for row in data.splitlines():
        if any(token in row for token in ('Brought up ','R5_LAB_BUSYBOX','R5_LAB_PROC','R5_LAB_READY','R5_APP_TASK','R5_THREAD','R5_LOCAL_BT_PROPERTY_SOCKET','R5_TEST_END','Entering exception monitor')):
            print(row[:186])
    print(json.dumps(results,indent=2))
    print(log)
    if not results['kernel'] or not results['stock_user_space']:return 1
    if results['exception']:return 2
    if mode not in ('probe','full') and done.decode() not in data and not (interactive and evidence.get('stop_requested')):return 3
    return 0
if __name__=='__main__':sys.exit(run(sys.argv[1] if len(sys.argv)>1 else 'probe'))
