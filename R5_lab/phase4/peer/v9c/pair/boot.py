"""Two unpatched 4.00 processors, separate private DDR, PCI DMA and GPIO.
The two socket endpoints are passed to QEMU only. No service process has
access to the line protocol. No host network, persistent drives or shares.
"""
from pathlib import Path
import argparse,contextlib,hashlib,json,os,re,shutil,socket,struct,subprocess as sp,sys,tempfile,time
D=Path(__file__).resolve().parent
B=D.parent
P=B.parent
sys.path[:0]=[str(B),str(P),str(P/'v9')]
import ram
import trials
FW=next(P.parents[2].glob('*_A7R5_4.00'))
BASE=P/'runs/joined'
DT=BASE/'guest.dtb'
APQ=P/'out/qemu-r5-ap9dual'
ARCHIVE=P/'build/dualboard.cpio'
def sha(f):
    with f.open('rb')as h:
        d=hashlib.sha256()
        for part in iter(lambda:h.read(4<<20),b''):d.update(part)
    return d.hexdigest()
def verify(path,want):
    if sha(path)!=want:raise ValueError('unexpected input '+path.name)
def board_menu(body,groups):
    """Diagnostic daughterboard only. One switch on AP GPIO17.6.
    Keep all twelve factory records. This does not implement the FRONT
    serial controller, and is never evidence for its factory wiring."""
    n,first=struct.unpack_from('<HI',body,256+6*0x112)
    tag=struct.unpack_from('<I',body,258+6*(groups+first))[0]
    pos=tag&0xffffff
    if n!=8 or tag!=0xff071d02 or struct.unpack_from('<H',body,pos)!=(4632,):
        raise ValueError('key descriptor')
    pos+=2
    head=struct.unpack_from('<6I',body,pos)
    row=pos+24+64*11
    button=list(struct.unpack_from('<16I',body,row))
    if (head!=(0x214e4942,0x348,1,0x348,1,0x300) or
            button[:11]!=[0,2,17,18,1,0,0,10,2,0x66,1] or any(body[row+64:row+128])):
        raise ValueError('key profile')
    # Input.ko scans the supplementary contact in the normal GPIO group.
    # The code is the factory MENU identifier, CP table row 32.
    if struct.unpack_from('<I',body,0x15d514+24+32*64+36)!=(0x1ab,):
        raise ValueError('MENU code')
    button[3],button[4],button[9]=6,0,0x1ab
    struct.pack_into('<16I',body,row+64,*button)
    for i in (1,3,5):struct.pack_into('<I',body,pos+4*i,head[i]+64)
    return dict(descriptor='0x01120000',original_rows=12,extra_rows=1,
                gpio='AP17.6',active=1,code='0x1ab',stock_front=False)
def power_on_seed(f,menu=False):
    """Provision an isolated virtual body, before CPU reset, in place
    of the bootloader. Never call Backup_write from a guest helper.
    4.00 upm.ko k_upm_setup_boot_factor reads 128 bytes, record 51/4a.
    Boot inputs only. No state for the imaging services. A reset
    EECAP and BIS report uses the same board profile as power.c.
    """
    body=bytearray(ram.factory())
    groups=struct.unpack_from('<I',body,16)[0]
    n,first=struct.unpack_from('<HI',body,256+6*0x51)
    tag=struct.unpack_from('<I',body,258+6*(groups+first+0x4a))[0]
    if n<=0x4a or tag!=0x8004b5d4:raise ValueError('boot data descriptor')
    base=tag&0xffffff
    if struct.unpack_from('<32I',body,base)!=(0,)*7+(1,)+(0,)*24:raise ValueError('not factory')
    struct.pack_into('<III',body,base+4,2,1,1)
    struct.pack_into('<I',body,base+20,1)
    wiring=board_menu(body,groups) if menu else None
    size=sum(struct.unpack_from('<II',body,24))
    struct.pack_into('<I',body,32,sum(body[:32])+sum(body[36:size]))
    # These offsets are to two *disposable* ramdisk setting files,
    # outside the stock partition images, pinned by the CPIO hash.
    for name,offset in [('Backup.bak',507046820),('Backup.bin',509419432)]:
        f.seek(offset-64)
        head=f.read(64)
        if not head.rstrip(b'\0').endswith(('nmnt/ram/setting/'+name).encode()) or (
                hashlib.sha256(f.read(len(body))).hexdigest()!=ram.PP_SHA):
            raise ValueError('factory setting file')
        f.seek(offset);f.write(body)
    return dict(sha256=hashlib.sha256(body).hexdigest(),cold_mode=2,power_switch=1,eecap=1,bis=1,
                record='0x0051004a',source='virtual body at reset',menu_switch=wiring)
def prep(folder,a):
    original=BASE/'guest.json'
    verify(original,'70cb63ef8050ca9e35aa0483b8157a2e7b742387a269b348665c8e22b56574f6')
    m=json.loads(original.read_bytes())
    verify(DT,m['dtb'])
    kernel=FW/'fs/nflasha3/vmlinux.bin'
    av=kernel.with_name('av-cam.bin')
    verify(kernel,m['kernel'])
    verify(av,m['av_camera'])
    verify(ARCHIVE,m['ramfs'])
    ch=m['command']
    cmdline=ch[ch.index('-append')+1]
    if 'blacklist' in cmdline or 'init=/init' not in cmdline:raise ValueError('AP dt')
    # Change only our disposable board's shell script, never embedded
    # stock partitions. Fixed-length edits leave load addresses unchanged.
    image=folder/'ramfs.cpio'
    shutil.copyfile(ARCHIVE,image)
    with image.open('r+b')as f:
        for _ in range(20000):
            header=f.read(110)
            if header[:6]!=b'070701':raise ValueError('expected newc')
            size=int(header[54:62],16); length=int(header[94:102],16)
            name=f.read(length).rstrip(b'\0').decode()
            f.seek(-f.tell()%4,1)
            if name=='nmnt/board/insmod_drv2':
                offset=f.tell();script=f.read(size)
                if script!=(P/'build/dualboard.board/insmod_drv2').read_bytes():
                    raise ValueError('AP board script')
                script_size=size
                f.seek(-size%4,1)
                continue
            if name=='nmnt/board/setup_console':
                pos=f.tell();console=f.read(size)
                if console!=(P/'build/dualboard.board/setup_console').read_bytes():
                    raise ValueError('AP observation script')
                console=(D/'sample.sh').read_bytes()
                (folder/'sample.sh').write_bytes(console)
                if len(console)>size:raise ValueError('AP observation length')
                f.seek(pos);f.write(console.ljust(size))
                size=script_size
                break
            f.seek(size+(-size%4),1)
        else:raise ValueError('AP script missing')
        for s in [b'/nmnt/power board || fail "power_rc=$?"',
                  b'( /nmnt/lens ; echo "R5_LENS_EXIT rc=$?" ) &']:
            if script.count(s)!=1:raise ValueError(s)
            script=script.replace(s,b': # off'.ljust(len(s)))
        # Only in the provisioning trial, ask the guest HAL to create
        # the default file on a clean tmpfs. No paired devices or radio.
        start=script.index(b'echo R5_PREFLIGHT_BEGIN')
        stop=script.index(b'echo R5_PREFLIGHT_END',start)+len(b'echo R5_PREFLIGHT_END')
        script=script[:start]+b'@SETUP@'+script[stop:]
        script=re.sub(rb'^#[^\n]*\n',b'',script,flags=re.M)
        if a.provision:
            mode=b'''/nmnt/hal-stock --init --lazy || fail hal
echo R5_MAKE_BT_FILE
busybox cat /tmp_bt/bt_conf.cnf || fail bt_config
echo
echo R5_BT_FILE_END'''
        else:
            verify(D/'seed/virtual.cnf','a13c7418f4f6bf0f1383144474acc11d496fc6d12ae3b73a46d0e8e517c7c63e')
            seed=(D/'seed/virtual.cnf').read_bytes()
            if not (0<len(seed)<=512) or any(c<32 and c not in (9,10) for c in seed):
                raise ValueError('unexpected synthetic config')
            mode=b"busybox cat > /tmp_bt/bt_conf.cnf <<'R5BTEND'\n"+seed+b"R5BTEND\necho R5_BT_FILE_READY"
        script=script.replace(b'@SETUP@',mode).ljust(size)
        if b'LD_PRELOAD'in script or b'/nmnt/peer'in script or len(script)!=size:
            raise ValueError('AP helper')
        f.seek(offset);f.write(script)
        power=power_on_seed(f,a.menu_switch) if not a.provision else None
    (folder/'board.sh').write_bytes(script)
    args=[str(APQ),'-machine','virt,gic-version=2,secure=off,dtb-randomness=off,memory-backend=ddr',
          '-accel','tcg,thread=multi','-cpu','cortex-a35,cntfrq=2000000','-m','24576','-smp','4',
          '-nodefaults','-no-reboot','-display','none','-monitor','none','-serial','stdio','-nic','none',
          '-kernel',str(kernel),'-append',cmdline,
          '-object',f'memory-backend-file,id=ddr,size=24G,share=on,mem-path={folder/"ap.ddr"}']
    for source,addr in [(DT,0x400002000),(kernel,0x400080000),(image,0x544000000),(av,0x401000000)]:
        args+=['-device',f'loader,file={source},addr={addr:#x},force-raw=on']
    args+=['-device','loader,addr=0x400080000,cpu-num=0']
    observer=P/'out/ap-watch9dual.so'
    if a.seconds>=600 and a.desk:
        args+=['-qmp','unix:'+str(folder/'diagnose-ap')+',server=on,wait=off']
    args+=['-plugin',str(observer)]
    facts={k:m[k]for k in ('kernel','dtb','ramfs','av_camera')}
    facts.update(executable=sha(APQ),shell=sha(folder/'board.sh'),archive=sha(image),power_on=power,
                 service_proxy=False,external_exposure=False,lens_injection=False,power_write=False,
                 external_init=a.provision,plugin=sha(observer),ram_bytes=24<<30,
                 bt_file='guest HAL generation' if a.provision else sha(D/'seed/virtual.cnf'))
    return args,facts
def ddr(folder,name,size):
    path=folder/(name+'.ddr')
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_RDWR|os.O_NOFOLLOW,0o600)
    os.ftruncate(fd,size<<30)
    return os.fdopen(fd,'r+b',buffering=0)
def opts(s,ddr,**env):
    base={'PATH':os.environ['PATH'],'LC_ALL':'C.UTF-8'}
    return dict(pass_fds=(s.fileno(),ddr.fileno()),env=dict(base,R5_GPIO_FD=str(s.fileno()),
              R5_REMOTE_DDR=str(ddr.fileno()),**env))
def savedata(cp,a,tmp):
    cp.request('stop')
    cp.meta['elapsed']=round(time.monotonic()-cp.origin,5)
    out=tmp/'verify.tmp'
    cp.request('pmemsave',val=0xf8000000,size=0x12470,filename=str(out))
    cp.meta['local_copy']=dict(address='0xf8000000',source='0x107f000',size=out.stat().st_size,digest=sha(out))
    # 1246c overlaps the first BSS word. The local image sets its IRQ
    # handler there with 111d0. Preserve the entire unaltered digest too.
    raw=out.read_bytes()
    cp.meta['local_copy'].update(before_bss=hashlib.sha256(raw[:0x1246c]).hexdigest(),
                                 vector0=hex(struct.unpack_from('<I',raw,0x1246c)[0]))
    out.unlink()
    if a.clv:
        # Both SRAM ranges are RAM. Observe only after the private CP
        # has stopped. These are probe addresses, never DMA targets.
        cp.meta['clv_probes']={}
        for address in (0xfe9ae000,0xfe9cb500):
            probe=tmp/f'clv-{address:x}.bin'
            cp.request('pmemsave',val=address,size=392*226,filename=str(probe))
            cp.meta['clv_probes'][hex(address)]=dict(file=probe.name,sha256=sha(probe))
        # 131 W1 interleaved CP SRAM. Private, read-only witness at stop.
        probe=tmp/'dst-fe1ef000.bin'
        cp.request('pmemsave',val=0xfe1ef000,size=1600*904,filename=str(probe))
        cp.meta['dst_probe']=dict(address='0xfe1ef000',file=probe.name,sha256=sha(probe))
        probe=tmp/'dst-fe9e9000.bin'
        cp.request('pmemsave',val=0xfe9e9000,size=1600*904,filename=str(probe))
        cp.meta['dst_probe_alt']=dict(address='0xfe9e9000',file=probe.name,sha256=sha(probe))
    cp.meta['memory']={s:cp.hmp('xp '+s)for s in ['/4wx 0x019e391c','/6wx 0x108d90',
        '/1wx 0x195e9dc','/6wx 0x193e9f4','/4wx 0x194ca14','/4wx 0x242d8000',
        *[f'/4wx {0x19d41a8+0x878*i:#x}' for i in range(4)],
        *[f'/8wx {0x3f80000+i*0x20000:#x}'for i in range(4)],*a.peek]}
def now():return time.monotonic_ns()//1000
def stalled_ap(folder):
    """Read-only AP register snapshot on pre-display stalls only."""
    report={}
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as q:
            q.settimeout(1.5)
            q.connect(str(folder/'diagnose-ap'))
            with q.makefile('rb') as stream:
                json.loads(stream.readline())
                def request(op,**kw):
                    q.sendall(json.dumps(dict(execute=op,arguments=kw)).encode()+b'\n')
                    while True:
                        reply=json.loads(stream.readline())
                        if 'event' not in reply:return reply
                request('qmp_capabilities')
                report['status']=request('query-status')
                for i in range(4):
                    report[str(i)]=request('human-monitor-command',
                        **{'command-line':'info registers','cpu-index':i})
    except Exception as err:
        report['error']=repr(err)
    (folder/'ap-stall.json').write_text(json.dumps(report,indent=2))
def sample_ddr(tmp,ddrs):
    # CP-local physical, before alias translation. Offline IDT configuration
    # traces only, taken after halt. No guest feedback from these dumps.
    for start in (0x33283f00,0x3328df00):
        (tmp/f'idt-{start:x}.bin').write_bytes(os.pread(ddrs[1].fileno(),0x600,start))
    # Two different local buffers. These are observed only after stopping.
    for name,f,base in [('ap',ddrs[0],(15<<30)+0x3f80000),('cp',ddrs[1],0x3f80000)]:
        (tmp/(name+'-rings.bin')).write_bytes(os.pread(f.fileno(),0x80000,base))
    # The physical LIRO destinations observed in B59 are on CP board
    # DDR. Save only buffers with an entire sequence of W5 PCI writes.
    # Never call the compatibility panel callback or edit the framebuffer.
    bus=tmp/'ap-bus.tsv'
    if not bus.is_file():return
    slots={0x83d000000:0,0x83d140000:0}
    with bus.open() as h:
        for line in h:
            row=line.split()
            if len(row)<4 or row[1]!='W' or row[3]!='256':continue
            addr=int(row[2],16)
            for base,cursor in slots.items():
                if not base<=addr<base+0x140000:continue
                slots[base]=256 if addr==base else cursor+256 if addr==base+cursor else 0
    for base,cursor in slots.items():
        if cursor!=0x140000:continue
        block=os.pread(ddrs[1].fileno(),cursor,base-0x800000000)
        if len(block)==cursor:(tmp/f'cp-layer-{base:x}.bin').write_bytes(block)
def run(a,tmp,stack,*,interactive=False):
    if interactive:
        if not (re.fullmatch(r'user-[0-9a-f]{32}',a.test) and a.hands_on and a.panel_output
                and a.front_menu and a.desk and not a.qualification and not a.provision):
            raise ValueError('interactive session')
    else:
        trials.ready(a.test)
    dest=B/('bench' if interactive else 'runs')/a.test
    if not 5<=a.seconds<=(7200 if interactive else 700):raise ValueError('duration')
    if a.qualification and not (a.desk=='setup' and a.front_menu and a.m_dial and
                                not a.hands_on and a.target and a.panel_output):
        raise ValueError('qualification requires front switches, setup, target and LCD')
    if shutil.disk_usage(tmp).free<32<<30:raise RuntimeError('private DDR disk headroom')
    args,meta=prep(tmp,a)
    ddrs=[stack.enter_context(ddr(tmp,k,n))for k,n in [('ap',24),('cp',2)]]
    if os.fstat(ddrs[0].fileno()).st_ino==os.fstat(ddrs[1].fileno()).st_ino:raise ValueError('DDR')
    aps,cps=(stack.enter_context(s)for s in socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET))
    (tmp/'frames').mkdir()
    (tmp/'keys.in').touch()
    (tmp/'contacts.in').touch()
    desk=None
    if a.desk:
        from desk import Desk
        desk=Desk(tmp,B/'bench'/a.test,a.desk=='setup',a.menu_switch,a.m_dial,a.front_menu)
        meta['front_menu']=a.front_menu
        meta['physical_m_test']=a.m_dial
        if a.hands_on:
            desk.check.clear()
        meta['panel_output']=a.panel_output
        if a.clv and a.m_dial and desk.menu and a.desk=='setup':
            meta['after_setup']=''.join(desk.check)
        if a.qualification:
            from tour import Tour
            desk.check.clear()
            desk.tour=Tour()
            meta['after_setup']=desk.tour.keys
        meta['desk']=a.desk
    # boot/timer.py installs MMIO f1042000..f1045fff and IRQs 232..235.
    # cntfrq alone only drives CNTVCT, not utimer_get_syscnt.
    apopts=opts(aps,ddrs[1],R5_TIMER_BANK='1',R5_AP_ALIAS='1',R5_IRQ_AP='1',R5_VIDEO_TRACE='video.log',
                R5_GFX_TRACE='gpe.log',R5_KEY_PATH='keys.in',R5_RAW_PATH=str(tmp/'frames'),
                R5_PANEL_STREAM=str(tmp/'frames'))
    meta['timer_bank']=dict(mmio='0xf1042000',irq=[232,233,234,235],enabled=True)
    apout=stack.enter_context((tmp/'ap.log').open('wb'))
    optical={}
    if a.target:
        if not re.fullmatch('[a-f0-9]{64}',a.target):raise ValueError('field map digest')
        source=B/'stimuli'/(a.target+'.u12')
        if source.stat().st_size!=1728*904*2:raise ValueError('field map size')
        stimulus=tmp/'light.u12'
        shutil.copyfile(source,stimulus)
        if sha(stimulus)!=a.target:raise ValueError('field map digest mismatch')
        optical['R5C_IRRADIANCE']=str(stimulus)
    if a.light_steps:
        if not a.target:raise ValueError('lighting requires optical input')
        cells=a.light_steps.split(',')
        if len(cells)>16 or any(not re.fullmatch(r'[0-9]{1,5}=[0-9]{1,5}',v) for v in cells):
            raise ValueError('expected VD=Q12 comma-separated illumination')
        prev=-1
        for cell in cells:
            start,level=map(int,cell.split('='))
            if start<=prev or start>65535 or level>16384 or (prev<0 and start):
                raise ValueError('illumination schedule range')
            prev=start
        optical['R5C_LIGHT_STEPS']=a.light_steps
    if a.stationary:optical['R5C_STATIONARY']='1'
    if a.motion_after:
        if a.stationary or not a.target or not 0<a.motion_after<=65535:raise ValueError('motion delay')
        optical['R5C_MOTION_AFTER']=str(a.motion_after)
    meta['optical_input']=dict(stationary=a.stationary,steps=a.light_steps or '0=4096',motion_after=a.motion_after)
    ap=None
    cp=ram.Instance(tmp,'qemu-r5-cp9dual',2,a.cp_shift,True,'local',
                    pair=dict(options=opts(cps,ddrs[0],**optical),local=tmp/'cp.ddr'))
    cps.close()
    cp.meta.update(campaign='v0.9-c',target=a.target,harness=sha(Path(__file__)),ap_boot=meta,requested_seconds=a.seconds,
        board_source={p.relative_to(B).as_posix():sha(p) for h in (B,D,D/'offline',B/'manual',B/'display',B/'irq')
                      for p in h.iterdir() if p.suffix in ('.py','.inc','.c','.h','.sh')})
    try:
        if interactive:
            cp.meta['campaign']='interactive-only'
        else:
            from sources import store_sources
            cp.meta['source_archive']=store_sources(cp.meta['board_source'])
            trials.started(a.test,cp.meta,a)
        cp.start(a.seconds)
        cp.meta['cp_us']=now()
        # Start the AP on the first valid high output from the real CP.
        # The parent observes the trace, never the control socket.
        next_sample=0.
        osal_size=-1
        last_osal=now()
        while True:
            remain=cp.origin+a.seconds-time.monotonic()
            if remain<=0:break
            if cp.log.tripped.wait(min(remain,.20 if desk else (.25 if not ap else (2 if a.seconds>80 else .75)))):
                cp.meta['early_stop']='first observed abort or watchdog'
                cp.sample();break
            if desk:
                if desk.stopped():
                    cp.meta['early_stop']='user panel stop'
                    break
                if a.panel_output:desk.publish()
                desk.poll()
            if time.monotonic()<next_sample:continue
            next_sample=time.monotonic()+(.23 if not ap else (1.9 if a.seconds>80 else .7))
            if not ap:
                bus=tmp/'cp-bus.tsv'
                high=bus.exists()and any(int(x.split()[3],16)&5==5 for x in bus.read_text().splitlines()
                                         if ' tx 'in x and len(x.split())==4)
                if high or time.monotonic()-cp.origin>=14:
                    meta['start_rule']='CP18.3'if high else 'timeout'
                    meta['start_us']=now()
                    ap=sp.Popen(args,cwd=tmp,stdin=sp.DEVNULL,stdout=apout,stderr=sp.STDOUT,**apopts)
                    aps.close()
            if ap and ap.poll()is not None:
                cp.meta['early_stop']='AP terminated';cp.sample();break
            cp.sample()
            if desk:desk.observe(cp.samples[-1],(tmp/'ap.log').stat().st_size)
            # OEM FINAL1 parks the primary and three secondary CPUs in
            # distinct idle loops. Never count this as a successful dwell.
            if len(cp.samples)>=3 and all(
               [int(cpu.get('R15','0'),16)&~4 for cpu in sample['regs']]
               in ([0x609118]+[0x609090]*3,[0x609110]+[0x609090]*3)
               for sample in cp.samples[-3:]):
                cp.meta['early_stop']='stock FINAL1 parked all cores'
                break
            if ap and desk and a.seconds>=600 and not desk.code:
                osal=tmp/'osal.tsv'
                size=osal.stat().st_size if osal.exists() else 0
                if size!=osal_size:osal_size,last_osal=size,now()
                if now()-meta['start_us']>=75_000_000 and now()-last_osal>=50_000_000:
                    cp.meta['early_stop']='no AP layer and no OSAL progress'
                    stalled_ap(tmp)
                    break
            if ap and (tmp/'ap.log').stat().st_size<48<<20:
                log=(tmp/'ap.log').read_bytes()
                if any(x in log for x in (b'Kernel panic',b'R5_LAB_FAILED',b'Entering exception monitor')):
                    cp.meta['early_stop']='AP fatal';break
        if not interactive:savedata(cp,a,tmp)
    except Exception as err:
        cp.meta['harness_error']=repr(err)
        cp.meta.setdefault('elapsed',round(time.monotonic()-cp.origin,5) if hasattr(cp,'origin') else 0)
        raise
    finally:
        if ap:
            if ap.poll()is None:
                ap.terminate()
                try:ap.wait(6)
                except sp.TimeoutExpired:ap.kill();ap.wait()
            meta.update(exit=ap.returncode,end_us=now())
        if desk and a.panel_output:
            desk.publish()
            meta.update(panel_publications=desk.panels,panel_contention=desk.busy)
        # QMP may close its stream before the quit reply. Keep the
        # original trial, including any fault, even when cleanup fails.
        try:
            cp.close()
        except Exception as err:
            cp.meta['shutdown_error']=repr(err)
            (tmp/'result.json').write_text(json.dumps(cp.meta,indent=2))
            print('CP shutdown',repr(err),cp.q.returncode,cp.meta.get('early_stop'))
        if not interactive:sample_ddr(tmp,ddrs)
        if desk:desk.done()
        if not interactive:dest.mkdir()
        if a.provision:
            log=(tmp/'ap.log').read_bytes()
            m=re.search(rb'R5_MAKE_BT_FILE\r?\n(.*?)\r?\nR5_BT_FILE_END',log,re.S)
            if m:
                data=m[1].replace(b'\r\n',b'\n')
                if (len(data)<=512 and data.endswith(b'\n') and data.startswith(b'[') and
                    all(k in (9,10) or 32<=k<=126 for k in data) and
                    not re.search(rb'R5_|^\[\s*\d+\.',data,re.M)):
                    (dest/'virtual.cnf').write_bytes(data)
                (tmp/'ap.log').write_bytes(log[:m.start(1)]+b'<virtual config omitted>'+log[m.end(1):])
        for f in tmp.iterdir():
            if interactive and f.name!='result.json':continue
            if not f.is_file()or f.suffix not in ('.tsv','.json','.log','.sh','.in','.bin'):continue
            if f.name in ('cp-first.bin','cp-factory.bin'):continue
            shutil.copyfile(f,dest/f.name)
        for name in (() if interactive else ('panel.r5','preview.r5','dma.r5')):
            frame=tmp/'frames'/name
            if frame.is_file():shutil.copyfile(frame,dest/frame.name)
    print(a.test,cp.meta.get('elapsed'),cp.meta.get('early_stop','dwell'),cp.meta['irq'],
          'CP',cp.q.returncode,'AP',meta.get('exit'),'started',meta.get('start_rule'))
    print([f.name+'='+str(f.stat().st_size)for f in dest.glob('*bus.tsv')])
    if cp.meta.get('shutdown_error') or cp.q.returncode:raise SystemExit(2)
def parser():
    p=argparse.ArgumentParser()
    p.add_argument('test')
    p.add_argument('--seconds',type=float,default=54)
    p.add_argument('--cp-shift',type=int,choices=(0,1),default=1,
                   help='ns per translated instruction = 2**shift for the whole CP cluster')
    p.add_argument('--peek',action='append',default=[])
    p.add_argument('--target',help='SHA-256 of the linear input file in v9c/stimuli (target.py)')
    p.add_argument('--stationary',action='store_true',help='keep the optical pattern stationary')
    p.add_argument('--motion-after',type=int,default=0,help='hold the scene still for N input VD intervals')
    p.add_argument('--qualification',action='store_true',help='physical dial and power menu guided by visible layers')
    p.add_argument('--light-steps',help='incident light in Q12, e.g. 0=4096,20=8192,52=2048. VD offsets from first input')
    p.add_argument('--desk',choices=('manual','setup'))
    p.add_argument('--hands-on',action='store_true',help='stop the contact guide after setup')
    p.add_argument('--panel-output',action='store_true',help='publish the most recent real LCD scan')
    keys=p.add_mutually_exclusive_group()
    keys.add_argument('--menu-switch',action='store_true',help='extra dry contact on AP17.6')
    keys.add_argument('--front-menu',action='store_true',help='stock FRONT MENU contact via SIO5')
    p.add_argument('--m-dial',action='store_true',help='move the physical ADC selector to detent 5 after setup')
    p.add_argument('--clv',action='store_true',help='capture stopped CLV SRAM, shorten the guided contact sequence')
    p.add_argument('--provision',action='store_true',help='guest-only Bluetooth factory setup')
    return p
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='r5-joint-')as tmp,contextlib.ExitStack()as stack:
        run(parser().parse_args(),Path(tmp),stack)
