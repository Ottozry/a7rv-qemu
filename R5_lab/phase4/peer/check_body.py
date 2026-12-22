"""Recheck the LIRO VM, its two transfer directions and the saved screen pixels.
Runs offline without booting a guest. --publish emits local evidence only.
"""
from pathlib import Path
import sys,json,re,struct,hashlib
from PIL import Image
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from pcie import check as base
import camera,liro,verify,stock
from stock import check,digest
from verify import path,lines,read
from peer_profiles import BODY,BLOCKS,ENDPOINT
OUT=HERE/'proof'
CN='r5_261222_123036_d2d34f'
FIRST='r5_261222_122828_bbb95a'
QT='r5_261222_122932_a82da8'
AREA='r5_261222_123439_ec7e45'
ROTARY='r5_261222_123647_dea847'
STARTS=["r5_261222_124158_6d077d","r5_261222_124241_fdcfba","r5_261222_124324_f62259","r5_261222_124407_d33057","r5_261222_124450_0b2a36","r5_261222_124535_9f64c3"]
ZH='r5_261222_124722_f37cc9'
EN='r5_261222_124623_5b0ef4'
IDLE='r5_261222_125120_fb5f87'
RESET=["r5_261222_125443_579fbc","r5_261222_125529_1e7b14"]
MEM=["r5_261222_125636_d5524e","r5_261222_125744_17bad2","r5_261222_125844_c11ccd"]

def control():
    names=('dispatchone','scubank','native1','native2')
    records={n:base.history(n) for n in names}
    s,bank,neg,pos=(records[n][1]for n in names)
    ref=records[names[0]][0]
    for name,(j,t) in records.items():
        check(all(j[k]==ref[k] for k in ('kernel','av_camera','key_profile','pci_snapshot')),name+' control')
        check(lines(path(name)/'keys.in')=='dddddeexdeemldrdu',name+' control keys')
    counts=lines(path('dispatchone')/'dispatch.tsv')
    check('ffffffc0012a0be4 107011937 107011937 0 0 0' in counts and 'R5_PLL lock=' not in s,'clock negative')
    check(bank.count('R5_PLL lock=')==3 and 'comm=liro-kliro_147' in bank and
          'dst=0x9281074e cmd=0x2001 bytes=8' in bank and 'op=0x2002' not in bank,'unanswered 2001')
    check('R5_OSD_READY' not in neg+pos and 'R5_EDMA off=10 val=5 ' not in neg and
          neg.count('ChipType Error SRC(0) DST(0)')==28,'raw address must fail')
    check('ChipType Error' not in pos and 'R5_EDMA off=10 val=5 rc=0 irq=1' in pos and
          'R5_DMM op=0x2a handle=0x8402 status=0' in pos,'remote extent')
    return {k:dict(board=j['emulator_sha256'],ramfs=j['ramfs'],serial=j['log_sha256'],
                pll_locks=t.count('R5_PLL lock='),chip_errors=t.count('ChipType Error'),
                write5_seen='R5_EDMA off=10 val=5 rc=0 irq=1' in t,
                gpe_readbacks=lines(path(k)/'gpe.log').count('READBACK id='))for k,(j,t) in records.items()}

def validate_adc(d,g):
    keys=lines(d/'keys.in')
    pulses=re.findall(r'^CONTACT n=(\d+) gpio=(\d+) elapsed=(\d+)$',g,re.M)
    down=re.findall(r'^KEY_DOWN n=(\d+) key=(.) adc=(\d+) draw=\d+ time=(\d+)$',g,re.M)
    up=re.findall(r'^KEY_UP n=(\d+) key=(.) draw=\d+ samples=(\d+) reads=(\d+) time=(\d+)$',g,re.M)
    check(len(pulses)==len(keys)==len(down)==len(up),d.name+' contact counts')
    previous=0
    ladder=dict(zip('euldr',(45,182,356,519,686)))
    for i,(k,(n,ko,v,t),(p,gpio,dt),(idx,ku,sc,total,at)) in enumerate(zip(keys,down,pulses,up),1):
        check(n==idx==p==str(i) and k==ko==ku and int(v)==ladder.get(k,1023),d.name+' contacts '+n)
        check(int(gpio)>0 and int(sc)>0 and int(at)-int(t)==int(dt)>=180000000,d.name+' sampling '+n)
        check(int(total)>=previous and (k not in ladder or int(total)>previous),d.name+' ADC hold '+n)
        previous=int(total)
    sums=[list(map(int,m))for m in re.findall(r'^ADC_SUM unit=(\d+) starts=(\d+) reads=(\d+) acks=(\d+) pressed=(\d+)$',g,re.M)]
    check([m[0]for m in sums]==[0,1] and sums[0][4]>=previous,d.name+' converter summaries')
    for _,count,reads,acks,_ in sums:
        check(count>=1024 and reads>=12*(count-2) and acks>=count,d.name+' converter results')
    return dict(presses=len(keys),arrows_or_enter=sum(k in ladder for k in keys),adc_start=[m[1]for m in sums],
                adc_reads=[m[2]for m in sums],min_samples=min((int(m[2])for m in up),default=None),
                max_samples=max((int(m[2])for m in up),default=None))

def display(d,g,t,j):
    name=d.name
    check(j['peer_profile'] in BODY and j['stock_adc'] and j['remote_display']==
          dict(profile='liro',address=0xe0000000,channel=5,capacity=0x1000000),name+' LIRO board')
    check(j['image_clock']==dict(address=0xf1388100,settle_ns=50000) and len(j['static_maps']['windows'])==5 and
          t.count('R5_PLL lock=')>=3 and not any(tag in t for tag in (
          'R5_OSD_READY','R5_OSD_SWAP','R5_ADC_REGISTER','R5_ADC_SAMPLE','[Icdt]','R5_LENS_EXIT',
          'R5_LAB_FAILED','R5_CCF_REJECT','R5_ROM_FAILED')),name+' ADC, clock and OSD status')
    modules=j['build']['devices']
    mounted=j['peer_profile'] in BLOCKS
    prefix='nmnt/' if mounted else 'simulation/'
    check('simulation/osd' not in modules and 'nmnt/osd' not in modules,name+' raw scanout')
    if j['peer_profile'] in ENDPOINT:
        from transport.check import display
        display(d,j,t,g)
    else:
        lens='out/mounts/lens' if mounted else 'out/osd-body'
        check(modules[prefix+'lens']==digest(HERE/lens) and
              modules[prefix+'sony_virtual_cp_transport.ko']==digest(HERE/'out/body.ko'),name+' transport')
        check('comm=liro-kliro_147' in t and 'R5_LIRO_OSD n=' in t,name+' LIRO')
        for tag in ('op=0x2001 size=8 answer=32','op=0x2a size=40 answer=40','op=0x2002 size=8 answer=0',
                    'handle=0x8402 status=0 bytes=16777216 bus=0xe0000000'):
            check(tag in t,name+' '+tag)
    check('R5_EDMA off=10 val=5 rc=0 irq=1' in t and
          'R5_EDMA off=58 val=200020 rc=0 irq=0' in t,name+' write5')
    rows=liro.receipts(d,g)
    check(len(rows)>1 and all(x['serial']==x['n']-1 for x in rows),name+' firmware counter')
    # Require a PCI receipt for every saved page or selection. Check it
    # against the AP scanout independently of the desktop navigation code.
    seen={r['frame']for r in rows}
    saved=[]
    for sub in ('pages','area','detents'):
        saved.extend((d/sub).glob('*.raw'))
    saved.extend(d.glob('*.raw'))
    for f in saved:
        check(digest(f) in seen,name+' PCI display '+f.name)
    check(verify.panel_proof.LANGUAGE in seen,name+' Language via PCI')
    irq={}
    for m in re.finditer(r'R5_FINAL_IRQ\s+(198|264|265):\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+',t):
        irq[m[1]]=sum(map(int,m.groups()[1:]))
    return dict(transfers=len(rows),bytes=len(rows)*0x140000,displayed_samples=len(saved),
                distinct_layers=len(seen),frames_received=[rows[0]['serial'],rows[-1]['serial']],
                last_packet=rows[-1]['payload'],last_layer=rows[-1]['frame'],
                differs_from_last_draw=sum(not r['current']for r in rows),
                missing_ap_digest=sum(not r['seen']for r in rows),irq_sample=irq,
                draw_log=digest(d/'gpe.log'))

def vm(name,boot_only=False):
    d=path(name)
    j,t=base.history(name)
    g=lines(d/'gpe.log')
    if name.startswith('r5_'):
        check(j['stream'] and '-plugin' not in j['command'] and 'stack_observer' not in j and
              not list((d/'frames').glob('*.raw')),name+' desktop')
    result=base.session(name,boot_only=boot_only)
    result.update(input=validate_adc(d,g),liro=display(d,g,t,j),profile=j['peer_profile'])
    return result


def trace_keys():
    d=path('lirokeys')
    s=vm(d.name)
    log=lines(d/'loop.log')
    keys=lines(d/'keys.in')
    check(keys==base.full_proof.SEQUENCE,'70 tracked keys')
    pairs=[(int(a,16),int(b,16))for a,b in re.findall(r' K id=(\w+) val=(\w+)',log)]
    check(set(pairs[:10])=={(v,0)for v in camera.CODES.values()} and
          pairs[10:12]==[(0x71c9,1),(0x71ca,1)],'original input state')
    check(pairs[12:]==[(camera.CODES[k],v)for k in keys for v in (1,0)],'all input transitions')
    writes=[]
    pressed=0
    for line in log.splitlines():
        m=re.search(r' K id=(\w+) val=00000001',line)
        if m and int(m[1],16) in camera.CODES.values():pressed+=1
        if pressed and ' T api=4 id=000002cf mode='+str(0x02cf027d) in line:writes.append(pressed)
    check(writes==[23,45,65] and all(keys[k-1]=='e' for k in writes),'APS-C writes')
    check(re.findall(r'R5_AREA_READ reg=2cf027d width=1 value=(\d)',lines(d/'guest.log'))==list('1021'),
        'guest setting values')
    return dict(session=d.name,guest=s,trace=digest(d/'loop.log'),pairs=len(keys),aps_c_writes=writes)

def memory(publish,series=MEM,normal='body',restore='memory',prefix='memory'):
    one,two,three=series
    rows=read(path(three)/'memory.json')
    order=[(one,'factory',1,None),(one,'selected',0,0),(two,'restored',0,0),
           (two,'disabled',0,None),(three,'reopened',1,None)]
    check([(r['session'],r['stage'],r['status'],r['saved'])for r in rows]==order,'preference history')
    check(len(set(series))==3 and [lines(path(n)/'keys.in')for n in series]==
          [base.full_proof.SEQUENCE[:k]for k in [23,15,15]],'memory keys')
    restored=path(two)
    j,t=base.history(two)
    check(j['recall']==dict(crop=0) and j['peer_profile']==restore and
        base.dt_read((restored/'guest.dtb').read_bytes())['/chosen']['r5,apsc']==bytes([0]) and
        'R5_RECALL reg=2cf027d prior=1 requested=0 read=0 width=1 rc=1 save=0' in t and
        'R5_AREA_READ reg=2cf027d width=1 value=0' in t,'original Backup service')
    for n in (one,three):
        j,t=base.history(n)
        check('recall' not in j and j['peer_profile']==normal and 'R5_RECALL' not in t,'normal boot')
    for row,want in zip(rows,[camera.PHOTO_FULL['cn'],'fbec2ae9b730c29c','65b06bbd951d003b',
                              '65b06bbd951d003b',camera.PHOTO_FULL['cn']]):
        d=path(row['session'])
        code=row['stage']
        sha=verify.export((d/(code+'.raw')).read_bytes(),prefix+'-'+code,publish)
        check(sha[:16]==row['frame']==want,code+' menu')
        if publish:(OUT/f'{prefix}-{code}-window.png').write_bytes((d/(code+'.png')).read_bytes())
    return rows

def window(name,lang,publish,prefix='liro'):
    result=base.window(name,lang,False)
    d=path(name)
    last=liro.layer((d/'frames/panel.r5').read_bytes())
    check(liro.sha(last)==result['frame_sha256'],name+' stable PCI layer')
    if publish:
        for x in d.glob('window-*.png'):
            (OUT/(prefix+'-'+lang+'-'+x.name[7:])).write_bytes(x.read_bytes())
        verify.export(last,prefix+'-'+lang+'-panel',True)
    return result

def report(publish):
    check(len(STARTS)==6 and len(RESET)==2 and len(MEM)==3 and ZH and EN and IDLE,'full test set')
    current=base.audit('body')
    saved=base.audit('memory')
    check(current['programs']==saved['programs']==base.audit('station')['programs'],'vendor files')
    names=[FIRST,QT,CN,ZH,EN,AREA,ROTARY,IDLE,*RESET,*STARTS,*MEM]
    check(len(set(names))==len(names),'session overlap')
    sessions={n:vm(n,boot_only=n in STARTS+RESET[:1])for n in names}
    count=lambda field:sum(s['liro'][field]for s in sessions.values())
    check(not count('missing_ap_digest') and not count('differs_from_last_draw'),'GPE/PCI cross-check')
    for n,data in sessions.items():
        check(not data['input']['presses'] or data['input']['min_samples']>0,n+' ADC')
        if 'pages' in [p.name for p in path(n).iterdir()]:
            check(data['liro']['displayed_samples']==57,n+' PCI pages')
        irq=data['liro']['irq_sample']
        if n in (QT,CN,AREA,ROTARY):
            check(irq.get('198',0)>1 and min(irq.get(k,0)for k in ('264','265'))>0,n+' interrupts')
    windows={lang:window(n,lang,publish)for lang,n in [('cn',QT),('en',EN)]}
    launches=[base.start(n)for n in STARTS]
    data=dict(profile='body',stock=current,memory_inputs=saved,seed=base.seed(),controls=control(),
              sessions=sessions,starts=launches,windows=windows,cn=base.screens(CN,'cn',False),
              zh=base.screens(ZH,'zh',False),area=base.full_proof.dynamic(False,verify.export,AREA),
              rotary=verify.rotary(False,ROTARY),trace=trace_keys(),memory=memory(publish),
              idle=dict(session=IDLE,seconds=verify.idle_check(IDLE)),
              restart=verify.restart_check(RESET,'liro-restart.png',publish),
              totals=dict(desktop_boots=len(sessions),keys=sum(s['input']['presses']for s in sessions.values()),
                          pci_writes=count('transfers'),pci_bytes=count('bytes'),
                          missing_ap=count('missing_ap_digest'),not_latest=count('differs_from_last_draw'),
                          pcie_stalls=sum(s['checks']['stalls']for s in sessions.values())))
    if publish:
        tmp=OUT/'liro.json.tmp'
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        tmp.replace(OUT/'liro.json')
    return data

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--publish',action='store_true')
    r=report(cli.parse_args().publish)
    print('PASS',r['totals'])
    print('PASS regular files',r['stock']['stock_files'],'clean boots',[x['language_s']for x in r['starts']])
    print('PASS screens',len(r['cn']['frames']),len(r['zh']['frames']),'dial',len(r['rotary']['positions']),
          'input pairs',r['trace']['pairs'],'crop writes',r['trace']['aps_c_writes'])
    print('PASS screenshots, recall, reset, restart, idle seconds',r['idle']['seconds'])
