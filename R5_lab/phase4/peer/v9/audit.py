"""Offline, read-only review of a frozen stock CP test campaign.

No VM launches. With --write, create the derived report files only. With
no options, compare them and input hashes against the archived copies.
"""
from pathlib import Path
import argparse, collections, csv, hashlib, io, json, math, re, struct, sys

HERE = Path(__file__).resolve().parent
PEER = HERE.parent
sys.path.insert(0, str(PEER))
from v7.boot import IMAGE, SHA
from factory9 import cp_layout, PP, PP_SHA
RUNS = (
    '01-scheduler','02-tomco','02-tomco-init','03-watchdog','04-dma',
    '05-gpio-bootstrap','06-control-bus','07-full-bk4','08-image-clock',
    '09-signal-timing','10-scu-fields','11-cp-bootdata','12-compare-clock')
TID_COUNT = 277
INIT_COUNT = 14
TINIB_FN = 0xe774e0
TCB = 0x19d6604
NAME = 0xe7a478
INIT_FN = 0xe7a950
INIT_NAME = 0xe7aa64
PROOF = PEER/'proof'/'v9'
COMPAT = PEER/'proof'/'v8-disp'/'r5_261226_164227_414be7'
def require(value, note):
    if not value:
        raise ValueError(note)
def sha(blob):
    return hashlib.sha256(blob).hexdigest()
def digest(path):
    with path.open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
        return h.hexdigest()
def rows(path):
    with path.open(encoding='ascii') as f:
        return [s.split() for s in f if s.strip()]
def table(header, records):
    buf=io.StringIO()
    csv.writer(buf,delimiter='\t',lineterminator='\n').writerows([header,*records])
    return buf.getvalue()
def packed(obj):
    return json.dumps(obj,indent=2,ensure_ascii=False)+'\n'
def before(items,stop):
    return items[:next((i for i,line in enumerate(items) if stop(line)),len(items))]
def review():
    image=IMAGE.read_bytes()
    require(sha(image)==SHA and digest(PP)==PP_SHA,'unexpected stock image')
    def word(addr):return struct.unpack_from('<I',image,addr-0x108000)[0]
    def name(addr):
        pos=word(addr)-0x108000
        return image[pos:pos+128].split(b'\0',1)[0].decode('ascii')
    require(word(0xe7a020)==TID_COUNT,'task count')
    tasks={i+1:(name(NAME+4*i),word(TINIB_FN+40*i)) for i in range(TID_COUNT)}
    init=[(name(INIT_NAME+4*i),word(INIT_FN+20*i)) for i in range(INIT_COUNT)]
    require(tasks[85][0]=='CAM_AE' and tasks[169][0]=='JPEG','name alignment')
    require(len({s[:2] for s in RUNS})==12,'budget mismatch')
    history=[]
    sources=[IMAGE,PP,IMAGE.with_name('tomco.txt'),IMAGE.with_name('DmmCfg.bin')]
    # Old probes do not have the per-return callbacks. Leave those cells blank.
    for label in RUNS:
        folder=HERE/'runs'/label
        r=json.loads((folder/'result.json').read_bytes())
        require(r['image']==SHA and r['exit']==0 and r['isolation']=='CP only',label)
        require(all(r[k] is False for k in ('external_exposure','ap','service_emulator')),label)
        raw=rows(folder/'cp.tsv')
        tb=before(rows(folder/'blocks.tsv'),lambda x:x[3] in ('128190','12818c'))
        observed={int(x[3],16) for x in tb}
        events=before(raw,lambda x:x[3]=='exception' and x[5] in ('128190','12818c'))
        def of(kind):return [x for x in events if x[3]==kind]
        starts=collections.defaultdict(list)
        for x in of('start'):
            i,rem=divmod(int(x[5],16)-TINIB_FN,40)
            require(rem==0 and i+1 in tasks and tasks[i+1][1]==int(x[6],16),label+' task')
            starts[i+1].append(int(x[0]))
        entered=[n for n,addr in init if addr&~1 in observed]
        returned=[]
        for x in of('init_ret'):
            j=len(returned)
            require(int(x[5],16)==INIT_NAME+4*j and word(INIT_NAME+4*j)==int(x[6],16),
                    label+' invalid return marker')
            returned.append(int(x[0]))
        exc=(folder/'exceptions.log').read_text(encoding='utf8')
        faults=re.findall(r'(?:DFAR|IFAR) (0x[0-9a-fA-F]+)',exc)
        history.append([label,r['elapsed'],len(entered),len(returned) if int(label[:2])>=7 else '',
                        len(starts),faults[0] if faults else '','/'.join(map(str,r['irq']))])
        sources.extend(folder/f for f in ('result.json','exceptions.log','blocks.tsv','cp.tsv','uart.log')
                       if (folder/f).is_file())
    require(len(entered)==14 and len(returned)==13 and init[13][0]=='USER_TSK_INIT2','initializers')
    require(len(starts)==32 and not {85,111,126,151,169}.intersection(starts),'task discrepancy')
    # The shared entry point at b0d0db cannot establish task identity.
    # Use the task table load, and count resume slots independently by TCB.
    resumed=collections.Counter()
    for x in of('resume'):
        idx,rem=divmod(int(x[5],16)-TCB-28,88)
        require(rem==0 and idx+1 in tasks,'unexpected task resume slot')
        resumed[idx+1]+=1
    require(set(resumed)==set(starts),'start/resume ID mismatch')
    picks=collections.Counter(int(x[5],16) for x in of('pick'))
    require(set(picks)=={0x19d41ac+i*0x878 for i in range(4)},'per-core scheduler access')
    task_rows=[]
    for i,(task,entry) in tasks.items():
        first=starts.get(i,[])
        if first:require(entry&~1 in observed,task+' entry not reached')
        task_rows.append([i,task,hex(entry),hex(TINIB_FN+40*(i-1)),hex(TCB+88*(i-1)),
                          'start' if first else 'unobserved',first[0] if first else '',resumed[i]])
    first_tb={int(x[3],16):int(x[0]) for x in tb}
    init_rows=[[i+1,task,hex(entry),first_tb[entry&~1],returned[i] if i<len(returned) else '']
               for i,(task,entry) in enumerate(init)]
    abort=next(x for x in raw if x[3]=='exception' and x[5]=='128190')
    require(abort[4]=='badf36' and faults[0]=='0xf1388258','different first abort')
    require(all(k in observed for k in (0x1514c4,0xbb95a4,0xbb8898,0xbadeec,0xbadf20)),
            'missing path to the failing write')
    fields=[struct.unpack_from('<IIBBH',image,0xe66164-0x108000+12*j) for j in (5,6)]
    require(fields==[(5,0x250,0,2,0),(6,0x250,2,2,0)],'unexpected SCU table')
    require(of('dmm_index')[0][5:7]==['194ca14','24b21c8'] and
            of('dmm_lookup')[0][5:7]==['24b21c8','173762'],'stock DMM lookup')
    require({i[6] for i in of('dmm_source')}=={'9a08e00'},'stock DMM input')
    require('0x0000aa58' in r['memory']['/4wx 0x194ca14'],'DMM read offset')
    require([x[6] for x in of('bk4')]==['4000000','4155000'],'local backup order')
    edges=[(x[5],x[6]) for x in of('W') if x[5].startswith(('f48','f49'))]
    expected=[('f49300ec','0'),('f49300e4','0'),('f49300e8','17')]
    for i in range(3,6):expected.extend([(f'f48{i}0100','0'),(f'f48{i}00f8','3ff')])
    require(edges==expected+[('f49300ec','1')] and 0x15148c in observed,'counter setup')
    require({int(i[1]) for i in of('irq') if i[5]=='128198'}=={0,1,2,3},'IRQ vector')
    require(any(i[5:7]==['f13a200c','1e'] for i in of('R')),'timer interrupt not seen')
    require(r['elapsed']<600 and r['requested_seconds']==38,'bounded trial')
    require(r['launcher']==digest(HERE/'resident.py'),'launcher change')
    for field,path in [('observer','cp-watch9.so'),('executable','qemu-r5-cp9')]:
        require(r[field]==digest(PEER/'out'/path),field+' binary changed')
    stock={hex(v):path.read_bytes() for v,path in zip((0x108000,0x100000,0x9a08e00),
                                                      (sources[0],sources[2],sources[3]))}
    stock['0x4000000']=cp_layout()[0]
    require(set(r['inputs'])==set(stock),'unexpected inputs')
    for addr,data in stock.items():
        v=r['inputs'][addr]
        require(v['bytes']==len(data) and v['digest']==sha(data),'loaded bytes '+addr)
    # Independent re-count of the previously completed compatibility check.
    disp=json.loads((COMPAT/'disp-timing.json').read_bytes())
    timing={}
    for title,keys in [('up','u'),('left_right','lr'),('all','ulr')]:
        values=sorted(x['lcd'] for x in disp if x['key'] in keys)
        timing[title]=dict(n=len(values),min=values[0],max=values[-1],
                           p95_nearest_rank=values[math.ceil(.95*len(values))-1])
    sdf=[json.loads(s) for s in (COMPAT/'sdf.jsonl').read_text().splitlines()]
    timing.update(blanks=sum(i['blank_samples'] for i in disp),requests=len(sdf),
                  cache_hits=sum(bool(i.get('cached')) for i in sdf))
    require(timing['blanks']==0 and len(disp)==16 and timing['cache_hits']==44,'playback evidence')
    old=PEER/'diagnostics'/'v8-before'
    before_paths=[old/i/'gpe.log' for i in ('r5_261226_162407_08777b','r5_261226_162637_9fb864')]
    reproduced=COMPAT.parent/'r5_261226_163744_244b9e'/'gpe.log'
    for original in before_paths:
        log=original.read_text(encoding='utf8',errors='replace')
        require('SD8_DMM_FAILED op=20 unit=50b3f' in log and
                re.search(r'SD8_POOL op=24 .*rc=-69',log),original.name)
    require(re.search(r'op=24 id=ffffffff .*n=6 ',reproduced.read_text(errors='replace',encoding='utf8')),
            'reproducer does not show the exhausted pool')
    fixed=(COMPAT/'gpe.log').read_text(encoding='utf8',errors='replace')
    timing.update(lease_peak=max(map(int,re.findall(r'SD8_LEASE id=\w+ live=(\d+)',fixed))),
                  dmm_failures=fixed.count('SD8_DMM_FAILED'),declined=fixed.count('LINK_DECLINED'))
    require(timing['lease_peak']==4 and not (timing['dmm_failures'] or timing['declined']),'VDF leases')
    capture=json.loads((COMPAT/'capture.jsonl').read_bytes())
    card=json.loads((COMPAT/'card.jsonl').read_bytes().splitlines()[-1])
    photos={**card['photos'],**card['raw']}
    require(len(photos)==4 and photos['/DCIM/100MSDCF/DSC00004.ARW']==capture['scene']['arw']['sha256']
            and (capture['width'],capture['height'])==(9504,6336)
            and 'slot1 synced' in (COMPAT/'power.tsv').read_text(),'ARW or power sync')
    sources.extend([*before_paths,reproduced,PEER/'v8'/'version.json'])
    sources.extend(COMPAT/x for x in ['disp-timing.json','sdf.jsonl','gpe.log','steps.json',
                                     'capture.jsonl','card.jsonl','power.tsv'])
    sources.extend([PEER/'out'/'cp-watch9.so',PEER/'out'/'qemu-r5-cp9',
                    PEER/'v7'/'clock.inc',PEER/'pcie'/'image_clock.h',PEER/'v7'/'boot.py',
                    PEER/'pcie'/'reference.py',PROOF/'counter-selftest.txt'])
    sources.extend(p for p in HERE.iterdir() if p.suffix in ('.inc','.c','.py'))
    manifest={x.relative_to(PEER.parents[2]).as_posix():digest(x) for x in sorted(sources)}
    summary=dict(target='L4',stage=1,passed=False,stop='12/12 groups; first data abort in USER_TSK_INIT2',
                 stage_2_3_4='not started',evidence=label,cp_only=True,ap=False,
                 live_exchange=False,exposure_executor=False,service_emulator=False,
                 host_seconds=r['elapsed'],required_seconds=600,
                 scheduled_task_entries=len(starts),unobserved=TID_COUNT-len(starts),
                 dispatch_resume_slots=len(of('resume')),returns=len(returned),entered=len(entered),
                 irq_counts=r['irq'],pick_slot_reads_per_core=[picks[k] for k in sorted(picks)],
                 abort={'cpu':int(abort[1]),'pc':'0x'+abort[4],'vector':'0x'+abort[5],
                        'dfar':faults[0],'probe_ms':int(abort[0])},
                 dmm_config_bytes=len(stock['0x9a08e00']),dmm_index='0x024b21c8',
                 v8_compatibility_only=timing)
    return {'summary.json':packed(summary),
            'tasks.tsv':table(['id','stock_name','entry_raw','entry_slot','tcb',
                               'start_marker','first_probe_ms','resume_slot_reads'],task_rows),
            'init.tsv':table(['order','stock_name','entry_raw','first_tb_ms','return_marker_ms'],init_rows),
            'runs.tsv':table(['run','host_s','init_entered','return_markers','task_ids',
                              'first_fault_address','irq_cpu0_1_2_3'],history),
            'hashes.json':packed(manifest)}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true')
    write=p.parse_args().write
    artifacts=review()
    for filename,content in artifacts.items():
        dest=PROOF/filename
        if write:dest.write_bytes(content.encode('utf8'))
        else:require(dest.read_bytes()==content.encode('utf8'),filename+' mismatch')
    print('Evidence '+('written' if write else 'verified')+
          '. Stage 1 FAILED at group 12. Stages 2-4 not started.')
