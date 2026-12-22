"""Offline checks for A7R V AP boot with the PCIe test RAM and native timer.
Each prior control is evaluated under its own firmware and board conditions.
"""
from pathlib import Path
from PIL import Image
import sys, hashlib, json, re, struct, os
from functools import lru_cache

D=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(D),str(D.parents[1]/'boot')]
from board import dt_read
import camera,stock,verify,imager_proof,full_proof
from peer_profiles import BODY,VENDOR_INIT,BLOCKS,ENDPOINT
from stock import check,digest
from verify import path,read,lines
OUT=D/'proof'
COUNT=0x154375
CLOCK=2000000
FIXTURE='tar/0110_backup/SYSIPSX-DSLR/GL/CX89200_UC2.bin'
DT='tar/0800_appli/setting/cxd90057.dtb'
SOURCE_SHA='0fa2005692fdc7ca76f5148696efca30559b7043f568412b9c1cec971753f335'
PEER_SHA='c34ca8217e45d192d411e7c459fd6ce25cc5ca95e6c3129e61bb0c6155f04b2d'
QT0='r5_261222_112233_c9e332'
OLD_PAGES='r5_261222_112355_36be64'
NATIVE='rate2'
CAPTURES={'linkready':(15,23,27),'rate2':(39,47,51),'duty':(18,26,30)}
REGS=[(0xb08,COUNT),(0xb00,8),(0xb0c,0x4000000),(0xb10,4),
      (0xb14,0x40ef000),(0xb18,4),(0x30,4)]
audit=lru_cache(None)(stock.audit)
sha=lambda b:hashlib.sha256(b).hexdigest()

def seed():
    data=(stock.FW/FIXTURE).read_bytes()
    dt=(stock.FW/DT).read_bytes()
    manifest=(stock.FW/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()
    for f,b in ((FIXTURE,data),(DT,dt)):check(sha(b)+'  '+f in manifest,f)
    check(sha(data)==SOURCE_SHA and sha(data[0xef000:])==PEER_SHA,'fixture contents')
    check([m.start()for m in re.finditer(b'BK4\0',data)]==[12,0xef00c],'settings records')
    addr=struct.unpack_from('<I',data,0xef000)[0]
    length=sum(struct.unpack_from('<II',data,0xef018))
    check(addr==0x4000000 and COUNT==length==len(data)-0xef000,'address and length')
    check(dt_read(dt)['/timer']['clock-frequency']==struct.pack('>I',CLOCK),'stock timer')
    return dict(source=FIXTURE,sha256=SOURCE_SHA,record_sha256=PEER_SHA,offset=0xef000,
                size=length,timer_dt_sha256=sha(dt),counter_hz=CLOCK)

def history(n):
    d=path(n)
    j=read(d/'guest.json')
    check(j['log_sha256']==digest(d/'guest.log') and j['dtb']==digest(d/'guest.dtb'),n+' inputs')
    check(j['stop_requested'] and j['exit_code']==0 and not j['panic'],n+' shutdown')
    return j,lines(d/'guest.log')

def controls():
    h={n:history(n) for n in ('linkirq','linkcpu','linkdata')}
    bad,good,data=[h[n][1]for n in h]
    x,y,z=[h[n][0]for n in h]
    check(x['emulator_sha256']==y['emulator_sha256'] and
          x['build']['devices']==y['build']['devices'] and
          y['ramfs']==z['ramfs'] and x['dtb']==y['dtb']==z['dtb'],'eDMA controls')
    check('R5_LINK_IRQ enabled=ff target=0 edge=0 pending=0 active=0 level=ff' in bad
          and 'R5_PCITEST verified=0 rc=-110' in bad and 'R5_PCITEST step=' not in bad,
          'unrouted IRQ retained as a negative control')
    for name,s in [('linkcpu',good),('linkdata',data)]:
        check('R5_PCI_AFFINITY after=4' in s and 'R5_LINK_IRQ enabled=ff target=4' in s,name)
        for step in range(2):
            check(f'R5_PCITEST step={step} callback={0x72560001+step:x} rc=0 bytes=512' in s,name)
        check('R5_PCITEST verified=1 rc=0' in s and
              re.search(r'R5_IRQ_LIST 198:\s+0\s+0\s+2\s+0\s+GIC-0 198 Level',s),name+' callback')
        check(s.count('status=-19')>=2 and 'R5_ROM_STATUS' not in s,name+' no positive snapshots')
    check('R5_LINK_READ4 n=1393525 done=0 status=3' in good and 'R5_FRAME_DMA' not in good,'over-budget rejection')
    check(COPY in data and MATCH in data,'read-only fixture')
    return {name:dict(log_sha256=j['log_sha256'],board=j['emulator_sha256'],ramfs=j['ramfs'],
                      callback_pair='R5_PCITEST verified=1 rc=0' in s,
                      ch4_complete=MATCH in s,application_status=-19)
            for name,(j,s) in h.items()}

COPY=f'R5_LINK_READ4 n={COUNT} done={COUNT} status=0'
MATCH=f'R5_FRAME_DMA readback={COUNT} matches=1 sha256={PEER_SHA}'

def verify_device(d,j,t,n):
    profile=j['peer_profile']
    # The local board and the UART share stdout/stderr. A model trace
    # is always enclosed by two newlines (see wire.inc and build.py).
    # Only the guest parser sees the reconstructed byte stream. The
    # hardware trace and SHA-256 check still use the unedited original.
    uart=re.sub(r'\nR5_(?:EDMA|LINK_IRQ|LINK_READ4|FRAME_DMA) [^\n]*\n','',t)
    if profile in BODY:
        # With the new LIRO workers the same UART may carry a stock uid
        # warning within a kernel printk. Remove just that complete message
        # and inserted newlines. Require all record fields in original order.
        uart=uart.replace('No user exists for uid 0\n','').replace('\n','')
    check(profile in ('vpeer','vactive','station')+BODY and j['key_profile']==SOURCE_SHA,n+' board')
    check(j['pci_snapshot']==dict(size=COUNT,sha256=PEER_SHA,record_offset=0xef000,
        local=0x4040ef000,remote=0x404000000,readonly=True),n+' isolated memory')
    check(j['pci_dma']==dict(controller=0,port=1,spi=166,volatile_bar_bytes=16777216,storage=False),n+' bus')
    tree=dt_read((d/'guest.dtb').read_bytes())
    check(tree['/r5-pcie-i']['status']==b'okay\0' and
          tree['/pcie@10000000']['status']==b'disabled\0',n+' topology')
    check('R5_PCITEST' not in t and 'R5_CCF_REJECT' not in t and 'R5_ROM_FAILED' not in t,n+' service')
    if profile in ENDPOINT:
        from transport.check import device
        return device(d,j,t,tree)
    check('R5_LINK_ROM length=1393525 domain=pci writable=0 persistent=0' in t and
          'pci 0000:01:00.0: BAR 0: assigned [mem 0xe0000000-0xe0ffffff]' in t and
          'R5_ROM_READY id=51b36 bar=e0000000 ticket=72560000' in t,n+' BAR')
    check('R5_PCI_AFFINITY after=4' in t and 'R5_LINK_IRQ enabled=ff target=4' in t,n+' IRQ route')
    args=j['command']
    boot=args[args.index('-append')+1]
    startup=D/'build'/f'{profile}.init'
    if profile in VENDOR_INIT:
        startup=D/'build'/f'{profile}.board'/'insmod_drv2'
        prefix='nmnt/' if profile in BLOCKS else 'simulation/'
        check(digest(startup)==j['build']['devices'][prefix+'board/insmod_drv2'],n+' settings policy')
    check('Backup_load=1 Backup_save=0' in lines(startup)
          and 'init_pcidma' not in boot and 'udif_init_udif_pcie' not in boot,n+' original client')
    check('service=0x912503d0 ' in uart and 'op=0x4 size=8 answer=8' in uart and
          'op=0x3007 size=24 answer=24 ready=1 rc=0' in uart and
          'op=0x146 size=10 answer=12 ready=1 rc=0' in uart,n+' service sequence')
    states=re.findall(r'R5_ROM_STATUS task=(\d+) phase=(\d+) ticket=(\w+) status=(-?\d+)',uart)
    check(len(states)==2 and states==[(states[0][0],'3','72560000','0'),
          (states[0][0],'0','72560003','0')],n+' read lease')
    check(uart.count('service=0x903e0811 ')==uart.count('op=0x30 size=40 answer=40 ready=1 rc=0')==2,n+' replies')
    ops=[(int(a,16),int(b,16))for a,b in re.findall('R5_EDMA off=(\\w+) val=(\\w+) rc=0 irq=[01]',t)]
    k=ops.index((0xb08,COUNT))
    check(ops[k:k+7]==REGS and ops.count((0x30,4))==1 and (0x10,0) not in ops,n+' read4 doorbell')
    # QEMU writes its own device events synchronously. Guest printk may
    # reach the UART much later. Preserve order within each producer and
    # correlate them by the actual before/after sequence above.
    check(t.count(COPY)==t.count(MATCH)==1 and t.index('R5_EDMA off=30 val=4 rc=0 irq=1')
          <t.index(COPY)<t.index(MATCH)<t.index('R5_EDMA off=ac val=100010 rc=0 irq=0')
          and uart.index('phase=3 ticket=')<uart.index('phase=0 ticket='),n+' read then release')
    stalls=t.count('PCIe:STALL:')
    soc=n!='linkready'
    if soc:
        check(j['counter_hz']==CLOCK and j['timer_source']==digest(stock.FW/DT)
              and args[args.index('-cpu')+1]=='cortex-a35,cntfrq=2000000'
              and tree['/timer']['clock-frequency']==struct.pack('>I',CLOCK) and
              'timer(s) running at 2.00MHz' in t,n+' native counter')
    else:
        check('timer(s) running at 62.50MHz' in t and stalls>0,n+' previous counter')
    visits=lines(d/'events.tsv').splitlines()
    def stamp(token):
        return next((float(l.split('\t')[0]) for l in visits if l.endswith('\t'+token)),None)
    return dict(counter_hz=CLOCK if soc else 62500000,stalls=stalls,device_readback=PEER_SHA,
               delayed_uart='phase=3 ticket=' not in t[:t.index(COPY)],
               bytes=COUNT,owner=int(states[0][0]),acquire=0,release=0,
               bootin_s=stamp('R5_BOOTIN_BEGIN'),swap2_s=stamp('R5_OSD_SWAP seq=2'),
               background_reply='op=0x3006 size=24 answer=24 ready=1 rc=0' in t,
               unmapped_pcie_n='ERROR:pcie_root_ctrl:ch=4' in t,
               bridge_io_unassigned='BAR 7: failed to assign' in t)

def contact(d,t):
    g=lines(d/'gpe.log')
    keys=lines(d/'keys.in')
    pulses=[tuple(map(int,m))for m in re.findall(r'^CONTACT n=(\d+) gpio=(\d+) elapsed=(\d+)$',g,re.M)]
    check(len(pulses)==len(keys) and
          all(i==k and reads>0 and dt>=180000000 for k,(i,reads,dt) in enumerate(pulses,1)),d.name+' pulse')
    # printk and the menu console share a UART. In long captures the
    # literal screen transition can land inside the word "samples".
    # Remove only the known screen and swap messages and line breaks.
    # Require every original field and the exact sequence of key masks.
    keypad=re.sub(r'open screen: scr7001_100[23] -> scr7001_100[23]','',t)
    keypad=re.sub(r'R5_OSD_SWAP seq=\d+ id=8280084(?:d op=1003 unit=40[12] wh=1e00280 ack=6003|e op=1005 unit=0 wh=0 ack=6005) rc=0','',keypad)
    keypad=keypad.replace('\n','')
    pattern=r'R5_ADCKEY n=(\d+) mask=([0-9a-f]+) samples=(\d+)'
    adc=[(int(i),int(mask,16),int(samples))for i,mask,samples in re.findall(pattern,keypad)]
    expected=[2<<'euldr'.index(k) for k in keys if k in 'euldr']
    check([i for i,m,s in adc]==list(range(1,len(expected)+1)) and [m for i,m,s in adc]==expected
          and all(s>0 for i,m,s in adc),d.name+' ADC events')
    return dict(presses=len(pulses),adc=len(adc),interleaved=len(adc)-len(re.findall(pattern,t)),
                min_samples=min((s for i,m,s in adc),default=None),
                max_samples=max((s for i,m,s in adc),default=None),
                below_minimum_after_hold=sum(1 for i,k,dt in pulses if k<140),keys=keys)

def session(n,*,boot_only=False):
    d=path(n)
    j,t=history(n)
    profile=j['peer_profile']
    inputs=audit(profile)
    if n in ('origbus','joined'):
        inputs=dict(inputs,desktop=digest(D/'out/qemu-r5-link-first'))
    info=verify.check_launch(n,inputs,boot_only=boot_only)
    info['null_translation_logs']=t.count('ERROR:arch_va_to_phys:va=0x0')
    info.update(checks=verify_device(d,j,t,n))
    if profile=='station':
        info['input']=contact(d,t)
        if j.get('stream'):
            check('-plugin' not in j['command'] and 'stack_observer' not in j,n+' no probe')
    if n in CAPTURES:
        scan=imager_proof.frames(d)
        for k,control in zip(CAPTURES[n],(15,23,45)):
            f,=(d/'readbacks').glob(f'{k:03}_*.raw')
            check(digest(f).startswith(full_proof.PINS[control]) and (k,digest(f)) in scan,n+' scanout '+str(k))
    return info

def initial():
    a=seed()
    c=controls()
    names=[*CAPTURES,QT0]
    report={n:session(n)for n in names}
    x,y=[read(path(n)/'guest.json') for n in ('linkready','rate2')]
    check(all(x[k]==y[k] for k in ('ramfs','kernel','av_camera','emulator_sha256','peer_profile','pci_snapshot')),
          'timer experiment')
    check(report['rate2']['checks']['stalls']==0 and report['duty']['checks']['background_reply'],'timing')
    # Preserve the unsuccessful page traversal separately from positive sessions.
    j,t=history(OLD_PAGES)
    d=path(OLD_PAGES)
    check(len(list((d/'pages').glob('*.raw')))==8 and lines(d/'keys.in').endswith('l')
        and 'KEY_UP n=38 key=l ' in lines(d/'gpe.log'),'partial traversal')
    return dict(inputs=a,controls=c,diagnostic=report,early_stop=dict(session=OLD_PAGES,
        recorded=8,last_page=9,contact=38,log_sha256=j['log_sha256']))

CN='r5_261222_113001_ab5910'
ZH='r5_261222_114225_5836ef'
AREA='r5_261222_113507_2f2f7c'
VIEWS={'r5_261222_113403_796254':'cn','r5_261222_115138_0751bd':'en'}
RESET=["r5_261222_114038_f520a3","r5_261222_114123_ef2fc4"]
ROTARY='r5_261222_115247_9f5538'
OLD_ROTARY='r5_261222_113717_16bce0'
LOAD_TEST=["r5_261222_114622_763b58","r5_261222_114707_6dc559","r5_261222_114813_0c5b4d"]
EARLY_SAMPLE='r5_261222_114901_1bd17b'
IDLE='r5_261222_115900_322ce5'
STARTS=["r5_261222_115435_d017a6","r5_261222_115518_053eff","r5_261222_115602_0bac3c","r5_261222_115645_4e90cc","r5_261222_115729_b671cb","r5_261222_115813_35c585"]

def screens(n,lang,publish):
    data=verify.pages(publish,n,locale=lang)
    reference=verify.pages(False,full_proof.CN if lang=='cn' else full_proof.ZH)
    compare=[row['page'] for row,ref in zip(data,reference) if row['sha256']!=ref['sha256']]
    check(not compare or (compare==[2] and data[1]['sha256'][:16] in camera.HOME_CODES[lang][2:]
          and reference[1]['sha256'][:16] in camera.HOME_CODES[lang][2:]),(lang,compare))
    check(data[2]['sha256'].startswith(camera.PHOTO_FULL[lang]),lang+' shooting')
    return dict(session=n,frames=data,blink_difference=compare)

def window(n,lang,publish):
    d=path(n)
    steps={e['phase']:e for e in read(d/'qt-test.json')}
    check(steps['language']['code']==camera.BOOT and steps['menu']['code'] in camera.HOME_CODES[lang][2:],
          n+' guide')
    check(steps['shooting']['code']==camera.PHOTO_FULL[lang]==steps['compact']['code']
          ==steps['paused']['code']==steps['back']['code']!=steps['changed']['code'],n+' row returned')
    check(lines(d/'keys.in')==camera.GUIDES[lang][0]+'ldrdu',n+' button order')
    capture,=(d/'captures').glob('*.png')
    ref=path(CN)/'pages/03.raw' if lang=='cn' else next((path('fullenglish')/'readbacks').glob('010_*.raw'))
    scan=imager_proof.frames(d)
    presses=len(camera.GUIDES[lang][0])+3
    check(scan[(presses,digest(ref))]<scan[(presses+2,digest(ref))],n+' GPE after return')
    with Image.open(capture) as im:
        check(im.size==(640,480) and im.mode=='RGBA' and im.tobytes()==camera.rgba(ref.read_bytes()),n+' F12')
    if publish:
        for phase in steps:
            (OUT/f'system-{lang}-{phase}.png').write_bytes((d/f'window-{phase}.png').read_bytes())
        (OUT/f'system-{lang}-F12.png').write_bytes(capture.read_bytes())
    return dict(session=n,language_s=steps['language']['elapsed'],menu_s=steps['menu']['elapsed'],
                shooting_s=steps['shooting']['elapsed'],desktop_sha256=digest(d/'window-shooting.png'),
                frame_sha256=digest(ref),capture_sha256=digest(capture))

def start(n):
    d=path(n)
    x=read(d/'startup.json')
    frames=imager_proof.frames(d)
    check(lines(d/'keys.in')=='du' and x['ok'] and x['session']==n and x['exit']==0
        and x['u']==verify.panel_proof.LANGUAGE!=x['d']
        and frames[0,x['u']]<frames[1,x['d']]<frames[2,x['u']],n+' arrows')
    return dict(session=n,language_s=x['language_s'])

def repeat(n,reference):
    d=path(n)
    s=session(n)
    scan=imager_proof.frames(d)
    check('empty_observer' in read(d/'guest.json') and
          lines(d/'keys.in').startswith(lines(path(CN)/'keys.in')),n+' trace')
    expected=[(row['keys'],row['sha256'])for row in reference['frames']]
    check(all(pair in scan for pair in expected),n+' repeated control pages')
    log=lines(d/'empty.log')
    pcs=re.findall(r'^EMPTY (\d+) (\w+) (\w+) (\w+) ',log,re.M)
    total=s['null_translation_logs']
    check(len(pcs)==min(600,total)>0 and log.endswith('END '+str(total)+'\n'),n+' trace complete')
    mod=re.search(r'^grm_ma .* Live 0x(\w+) ',lines(d/'guest.log'),re.M)
    anchor=int(mod[1],16)
    check(all(int(i)==k and [int(a,16)-anchor for a in (x,y,z)]==[0xa24,0xa6c,0x194]
              for k,(i,x,y,z) in enumerate(pcs,1)),n+' allocator')
    s.update(pages_matched=len(expected),empty_trace=digest(d/'empty.log'))
    return s

def text_cache(n,reference):
    """Correlate rejected requests with frees and successful same-sized retries.
    The driver increments its count only on success. A rejection trace
    immediately after a request leaves the count unchanged.
    """
    s=repeat(n,reference)
    d=path(n)
    original=lines(path(CN)/'keys.in')
    check(read(d/'guest.json').get('pool_observer') and
          lines(d/'keys.in')==original+'ldr'+original[12:],n+' two laps')
    shift=len(original)+3-12
    scan=imager_proof.frames(d)
    for row in reference['frames']:
        k,h=row['keys']+shift,row['sha256']
        if row['page']==2:
            check(any(j==k and f[:16] in camera.HOME_CODES['cn'][2:] for j,f in scan),n+' home')
        else:
            check((k,h) in scan,(n,'repeat',k))
    text=lines(d/'empty.log')
    check(text.count('POOL 2 ')==s['null_translation_logs']==text.count('POOL 2 mpTextHeap '),
          n+' other pool')
    trace=[tuple(map(int,m)) for m in re.findall(r'^POOL (\d+) mpTextHeap 2097152 (\d+) (\d+) (\d+)$',text,re.M)]
    check(trace and trace[0]==(4,0,0,0),n+' allocation domain')
    live=high=freed=failed=ok=tries=recoveries=most=0
    requested=None
    for i,(op,count,size,align) in enumerate(trace[1:],1):
        check(count==live and op in (1,2,3),(n,'stock count',i,op,count,live))
        if op==3:
            live-=1
            freed+=1
        if op==2:
            check(trace[i-1][0]==1 and i+1<len(trace) and trace[i+1][0]==3,n+' failed allocation freed')
            failed+=1
            tries+=1
            most=max(most,tries)
            requested=trace[i-1][2:]
        if op==1:
            check(size>0 and (not requested or requested==(size,align)),n+' retry dimensions')
            if i+1==len(trace) or trace[i+1][0]!=2:
                live+=1
                ok+=1
                high=max(high,live)
                if requested:recoveries+=1
                requested=None
                tries=0
    check(live>0 and not requested and ok==live+freed and failed==s['null_translation_logs']
          and recoveries>0,n+' recovery')
    s.update(second_pass=57,cache=dict(pool='mpTextHeap',bytes=2097152,successful=ok,
        rejected=failed,freed=freed,recovered_requests=recoveries,longest_retry=most,
        high_water_count=high,final_count=live))
    return s

def controls_under_load():
    outcomes=[]
    for name,wanted in zip(LOAD_TEST,[True,False,True]):
        d=path(name)
        info=session(name,boot_only=True)
        events=read(d/'startup.json')
        log=lines(d/'guest.log')
        check(events['ok']==wanted and info['input']['keys']=='du',name+' concurrent')
        if wanted:
            start(name)
        else:
            pins=imager_proof.frames(d)
            check('rcu_preempt kthread starved for 2099 jiffies' in log and 'liro-kliro_1' in log
                  and (1,events['d']) in pins and (2,verify.panel_proof.LANGUAGE) not in pins
                  and 'u' not in events and info['input']['adc']==2,name+' retained timeout')
        outcomes.append(dict(session=name,language_s=events['language_s'],responded=wanted,
               serial=info['serial'],cpu_stall=bool('rcu_preempt kthread starved' in log)))
    # Earlier idle test took its final ps sample before the mapping.
    # Preserve as a UI-only check; not counted in the full system runs.
    d=path(EARLY_SAMPLE)
    j,t=history(EARLY_SAMPLE)
    b=verify.findings(t)
    check(not b['appfw_mapping'] and 'rcu_preempt kthread starved' in t and
          'liro-kliro_1' in t and 'comm=AppFw' in t and
          t.index('R5_TEST_END')<t.index('comm=AppFw'),EARLY_SAMPLE+' early snapshot')
    idle=dict(session=EARLY_SAMPLE,early_snapshot=True,serial=j['log_sha256'],
              idle_s=verify.idle_check(EARLY_SAMPLE),checks=verify_device(d,j,t,EARLY_SAMPLE))
    d=path(OLD_ROTARY)
    j,t=history(OLD_ROTARY)
    detents=read(d/'detents/progress.json')
    check(lines(d/'keys.in')==lines(path(ROTARY)/'keys.in')[:32] and
          len({v['position']for v in detents})==15 and not j['observations']['menu_interaction_verified'] and
          any(i==32 and h[:16] in camera.STANDBY[2:] for i,h in imager_proof.frames(d)),OLD_ROTARY)
    return dict(concurrent_starts=outcomes,early_idle=idle,
                old_rotary_assertion=dict(session=OLD_ROTARY,serial=j['log_sha256'],keys=32,
                    recognized_full_frame=True,completed_menu_return=False))

def validate(publish=False):
    report=initial()
    current=audit('station')
    check(current['programs']==audit('full')['programs'] and current['stock_elf']==563,'original userspace')
    check(STARTS and IDLE,'record clean cold starts and idle')
    names=[CN,ZH,AREA,*VIEWS,*RESET,ROTARY,*STARTS,IDLE]
    sessions={}
    for name in names:
        d=path(name)
        j=read(d/'guest.json')
        check(j['peer_profile']=='station' and j.get('stream') and name not in sessions,name+' desktop')
        check(not list((d/'frames').glob('*.raw')),name+' no automatic raw archive')
        info=session(name,boot_only=name in STARTS+RESET[:1])
        info['rcu_stall']='rcu_preempt kthread starved' in lines(d/'guest.log')
        sessions[name]=info
    cn=screens(CN,'cn',publish)
    zh=screens(ZH,'zh',publish)
    area=full_proof.dynamic(publish,verify.export,AREA,'system-area')
    views={lang:window(name,lang,publish)for name,lang in VIEWS.items()}
    launches=[start(n)for n in STARTS]
    dials=verify.rotary(publish,ROTARY)
    restart=verify.restart_check(RESET,'system-restart.png',publish)
    idle_s=verify.idle_check(IDLE)
    compare=repeat('mapper',cn)
    cache=text_cache('poolchecked',cn)
    report.update(profile='station',stock=current,sessions=sessions,starts=launches,cn=cn,zh=zh,windows=views,
        area=area,rotary=dials,restart=restart,idle=dict(session=IDLE,seconds=idle_s),
        allocation_probe=compare,cache_probe=cache,limits=controls_under_load())
    if publish:
        out=OUT/'system.json'
        tmp=out.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        tmp.replace(out)
    return report

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Check recorded A7R V 4.00 PCIe system sessions, offline.')
    parser.add_argument('--publish',action='store_true',help='save PNG files and proof/system.json')
    r=validate(parser.parse_args().publish)
    print('PASS original files',r['stock']['stock_files'],'ELF',r['stock']['stock_elf'],'PCIe bytes',COUNT)
    print('PASS desktop sessions',len(r['sessions']),'keys',sum(s['input']['presses']for s in r['sessions'].values()))
    print('PASS clean boots, seconds',[row['language_s'] for row in r['starts']])
    print('PASS menu pages',len(r['cn']['frames']),len(r['zh']['frames']),'dial positions',len(r['rotary']['positions']))
    print('PASS pause',r['idle']['seconds'],'s, restart, capture and full-frame / crop feedback')
    print('PASS repeated pages',r['cache_probe']['second_pass'],'cache',r['cache_probe']['cache'])
    print('Concurrent controls, arrow response',[item['responded'] for item in r['limits']['concurrent_starts']])
