"""Offline continuity and RPC proof. All times use one monotonic host epoch.
PPI30 is a system timer, not assumed to be per-core. Count all four cores'
exception IRQ counters and TCB restores separately. No guest modifications.
"""
from collections import Counter
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import argparse, json, re, struct, sys

B=Path(__file__).resolve().parent
P=B.parent
PROOF=P/'proof/v9c'
sys.path[:0]=[str(B/'pair/offline'),str(P),str(P/'v9')]
from windows import dwell, HEADER
from slots import slots
from causal import chain
from v7.boot import IMAGE, SHA

def ensure(x,msg):
    if not x:raise ValueError(msg)

def save(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    if path.is_file():ensure(path.read_bytes()==data,str(path))
    else:
        with path.open('xb')as out:out.write(data)

def tsv(rows):
    return ''.join('\t'.join(map(str,row))+'\n' for row in rows).encode('utf8')

def digest(f):
    h=sha256()
    with f.open('rb')as s:
        for block in iter(lambda:s.read(2<<20),b''):h.update(block)
    return h.hexdigest()

def inspect(n,write=False):
    boot=json.loads((PROOF/'trials'/f'{n}.boot.json').read_bytes())
    name=boot['name']
    p=B/'runs'/name
    meta=json.loads((p/'result.json').read_bytes())
    ap=meta['ap_boot']
    ensure([boot['cp'],boot['ap'],boot['harness']]==[meta['executable'],ap['executable'],meta['harness']],'board mismatch')
    ensure(meta['image']==SHA and digest(IMAGE)==SHA,'unrecognized CP image')
    ensure(meta['ap'] and meta['board']=='qemu-r5-cp9dual' and meta['shift']==0,'board')
    ensure(not any(meta[k] for k in ['service_emulator','external_exposure']),'CP compatibility path')
    ensure(not any(ap[k] for k in ['service_proxy','external_exposure','lens_injection','external_init','power_write']),'AP compatibility path')
    ensure(meta['board_source']['pair/boot.py']==boot['harness'],'boot source')
    arc=meta['source_archive']
    archive=PROOF/'sources'/arc['file']
    ensure(archive.parent==PROOF/'sources' and digest(archive)==arc['sha256'],'source archive')
    with ZipFile(archive) as z:
        ensure(json.loads(z.read('source-sha256.json'))==meta['board_source'],'source table')
        for f,h in meta['board_source'].items():
            ensure(sha256(z.read('v9c/'+f)).hexdigest()==h,'source '+f)
    image=IMAGE.read_bytes()
    def word(a):return struct.unpack_from('<I',image,a-0x108000)[0]
    def label(a):
        adr=word(a)-0x108000
        return image[adr:adr+128].split(b'\0')[0].decode('ascii')
    ensure(word(0xe7a020)==277 and label(0xe7a478+4*84)=='CAM_AE','task table')
    ev=[]
    starts=Counter()
    init=[]
    sched=[]
    with (p/'cp.tsv').open()as f:
        for line in f:
            a=line.split(None,4)
            if len(a)<5:continue
            op=a[3]
            if op not in ('window','start','schedule','pick','resume','init_ret'):continue
            a=a[:4]+a[4].split()
            if op=='start':
                i,r=divmod(int(a[5],16)-0xe774e0,40)
                ensure(r==0 and 0<=i<277 and word(int(a[5],16))==int(a[6],16),'task entry')
                starts[i+1]+=1
            elif op=='init_ret':
                k=len(init)
                ensure(int(a[5],16)==0xe7aa64+4*k and word(int(a[5],16))==int(a[6],16),'init return')
                init.append(label(int(a[5],16)))
            elif op=='schedule':
                if a[4]=='85':sched.append(int(a[6]))
            else:ev.append(a)
    log=(p/'exceptions.log').read_text(errors='replace')
    samples=meta['samples']
    rows,w=dwell(name,ev,meta,log)
    trace=slots(ev)
    restores=Counter()
    for row in rows:
        mask=int(row[HEADER.index('mask')],16)
        restores.update(i+1 for i in range(277) if mask>>(i)&1)
    task_rows=[['id','task','stock_entry','start_count','restore_windows','observed_after_ap']]
    missing=[]
    for i in range(1,278):
        key=label(0xe7a478+4*(i-1))
        task_rows.append([i,key,hex(word(0xe774e0+40*(i-1))),starts[i],restores[i],int(i in w['post_ap_resume_ids'])])
        if not starts[i] and not restores[i]:missing.append([i,key])
    post=[x for x in rows if x[1]>=ap['start_us']]
    ensure(bool(post),'missing scheduler windows')
    w.update(min_tasks=min(x[11]for x in post),min_restore_per_cpu=[min(x[i]for x in post)for i in range(7,11)],
             missing_ticks=sum(not sum(x[3:7])for x in post),window_gaps=sum(u[2]!=v[1]for u,v in zip(post,post[1:])),
             wnd_max_us=max(x[2]-x[1]for x in post),start_us=post[0][1],end_us=post[-1][2],
             cam_ae_wakeups=len(sched),first_last_ae_us=sched[0:1]+sched[-1:],irq_total=meta['irq'],
             max_ae_gap_us=max((v-u for u,v in zip(sched,sched[1:])),default=None))
    s=[x for x in samples if x['t']*1e6+meta['cp_us']>=ap['start_us']]
    ensure(len(s)>1 and all(len(x['regs'])==4 for x in s),'core samples')
    irq_delta=[min(v['irq'][i]-u['irq'][i]for u,v in zip(s,s[1:]))for i in range(4)]
    w.update(min_irq_delta=irq_delta,sample_count=len(s),running_samples=sum(x['running'] for x in s))
    live=[]
    for line in log.splitlines():
        if line.startswith('R5CP9 LCD field=') and ' live=1 'in line:
            live.append(dict(re.findall(r'(\w+)=(\w+)',line)))
    ensure(live,'no live DSI')
    t=lambda r:int(r['host_us'])
    menu=[r for r in live if r['open']=='0']
    after=[r for r in live if r['open']!='0' and t(r)>t(menu[-1])] if menu else []
    def stats(data):
        if not data:return {}
        delay=t(data[-1])-t(data[0])
        transitions=sum(x['r4']!=y['r4']for x,y in zip(data,data[1:]))
        return dict(count=len(data),first=t(data[0]),last=t(data[-1]),duration_us=delay,
                    first_n=int(data[0]['n']),last_n=int(data[-1]['n']),
                    guest_clock_span_ns=int(data[-1]['time'])-int(data[0]['time']),
                    changes=transitions,distinct_r4=len(set(m['r4']for m in data)),
                    distinct_rgb=len(set(m['rgb']for m in data)),
                    max_gap_us=max((t(b)-t(a)for a,b in zip(data,data[1:])),default=None),
                    fps_host=round((len(data)-1)*1e6/delay,4) if delay else 0,
                    changes_per_s=round(transitions*1e6/delay,4) if delay else 0)
    lcd=dict(all_live=stats(live),opaque=stats(menu),after=stats(after),published=ap['panel_publications'])
    exchanges=chain(p)
    matched={}
    for k,field in [('lens','task_to_dma'),('audio','task_33_store'),('panel','ordered')]:
        matched[k]=sum(bool(u[field] and u['ap_matched'] and u['reply'] and u['request_edge'] and
                            u['reply_edge'])for u in exchanges[k])
    matched['memory']=sum(bool(u['task_254_loads'] and len(u['subsequent'])==2)for u in exchanges['memory'])
    aptext=(p/'ap.log').read_text(errors='replace')
    findings={
      'regular_exit':not any(k in meta for k in ['early_stop','shutdown_error','harness_error']) and
                     not meta['exit'] and not re.search('DFAR|IFAR|EXPIRED',log) and
                     not re.search('Kernel panic|R5_LAB_FAILED|Entering exception monitor|OFF_BY_APO1|-> scr0039_shutdown',aptext),
      'cold_dual':ap['start_rule']=='CP18.3' and meta['cp_us']<ap['start_us']<ap['end_us'],
      'uninterrupted_600s':w['at_least_600s'] and all(x['running'] for x in s) and ap['end_us']-ap['start_us']>=600000000,
      'four_cores':min(irq_delta)>0 and min(w['min_restore_per_cpu'])>0 and min(trace['matched_restore_pc'])>0,
      'stock_timer_and_tasks':w['missing_ticks']==0 and w['min_tasks']>=2 and w['window_gaps']==0,
      'request_processing_reply_consumption':bool(sum(matched.values())),
      'continuous_ae':len(sched)>10 and sched[-1]>=t(live[-1])-5_000_000,
      'live_before_and_after':bool(menu and after and t(live[0])<t(menu[0]) and lcd['after']['changes']>=3),
      'lcd_600s':lcd['all_live']['duration_us']>=600000000 and t(live[-1])>=ap['end_us']-5_000_000}
    result=dict(name=name,board=boot['cp'],ap=boot['ap'],boot_utc=boot['utc'],result=digest(p/'result.json'),
        origin_us=meta['cp_us'],cp_seconds=meta['elapsed'],ap_seconds=(ap['end_us']-ap['start_us'])/1e6,
        scheduler=w,slot_pairs=trace['matched_restore_pc'],callback_disagreements=trace['callback_cpu_disagreement'],
        task_start_ids=len(starts),task_restored_ids=len(restores),unobserved=missing,init_returns=init,
        lcd=lcd,matched=matched,checks=findings,errors=meta['errors'],pass_system=all(findings.values()))
    if write:
        d=PROOF/'system'/name
        save(d/'windows.tsv',tsv([HEADER,*rows]))
        save(d/'tasks.tsv',tsv(task_rows))
        for key,doc in [('rpc',exchanges),('system',result)]:
            save(d/(key+'.json'),(json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode())
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=int)
    p.add_argument('--save',action='store_true')
    a=p.parse_args()
    report=inspect(a.run,a.save)
    print(report['name'],report['scheduler']['uninterrupted_observed_us'],report['matched'],report['checks'])
    if not report['pass_system']:raise SystemExit(1)
