"""Recount CP boots, pre-abort task IDs and missing steps. No VM access."""
from pathlib import Path
import argparse, collections, json, re, struct, sys
HERE=Path(__file__).resolve().parent
PEER=HERE.parent
sys.path[:0]=[str(PEER),str(PEER/'v9')]
from v9.audit import (require, sha, digest, rows, table, packed, before, IMAGE, SHA,
                      PP, PP_SHA, cp_layout, TID_COUNT, INIT_COUNT, TINIB_FN, NAME,
                      TCB, INIT_NAME, INIT_FN)
PROOF=PEER/'proof/v9b'
sys.path.insert(0,str(HERE/'pair/offline'))
from windows import dwell, HEADER
from causal import chain
from camera_flow import summarize
from slots import slots
from image_ports import image_ports
from zpd_flow import scan as zpd_scan
from pig_flow import scan as pig_scan
from manual_flow import manual
from sequence import sequence, transitions, frontier, FRONTIER
from timing import measure, HEADER as FRAME_HEADER
from screens import inspect as inspect_screen
SCREENS=[
    ('language','62-vd-latch',1,'03a7afcbe431280b'),
    ('date','62-vd-latch',4,'dbae1809732f895f'),
    ('shooting','67-sgc-frame',13,'6bcf74abbc15eaec'),
    ('hud-on','98-image-gates',14,'6bcf74abbc15eaec'),
    ('hud-off','98-image-gates',15,'36348dcce859bfa8'),
    ('dial-guide','122-zpd-mode',16,'99e025bd3e40a5da'),
    ('shooting-128','128-tdllv',14,'6bcf74abbc15eaec'),
    ('dial-128','128-tdllv',17,'99e025bd3e40a5da'),
]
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
    history=[]
    sources=[IMAGE,PP,IMAGE.with_name('tomco.txt'),IMAGE.with_name('DmmCfg.bin')]
    stock={hex(v):path.read_bytes() for v,path in zip((0x108000,0x100000,0x9a08e00),
                                                     (sources[0],sources[2],sources[3]))}
    stock['0x4000000']=cp_layout()[0]
    inputs={addr:sha(data) for addr,data in stock.items()}
    def number(x):return int(x.name.partition('-')[0])
    boots=sorted((x for x in (HERE/'runs').iterdir() if x.is_dir()),key=lambda x:(number(x),x.name))
    groups=collections.Counter(map(number,boots))
    missing=PROOF/'50-startup.txt'
    if missing.is_file():
        require('50-refv7 ' in missing.read_text() and not (HERE/'runs/50-refv7').exists(),
                'lost trial must not be counted twice')
        groups[50]+=1
        sources.append(missing)
    require(sorted(groups)==list(range(1,max(groups)+1)) and max(groups)<=128,'budget')
    require(max(groups.values())<=2,'unexpected third boot')
    if max(groups)>=94:
        from ram import IDT,idt_slot
        slot=hex(idt_slot(stock['0x4000000']))
        sources.append(IDT)
        stock[slot]=IDT.read_bytes()
        inputs[slot]=sha(stock[slot])
    all_starts=collections.defaultdict(list)
    phases=[]
    schedule=[]
    durations={}
    transactions={}
    vd_intervals=[]
    frame_stats={}
    camera_flow={}
    zpd_flow={}
    pig_flow={}
    manual_flow={}
    cp_slots={}
    for folder in boots:
        label=folder.name
        group=number(folder)
        r=json.loads((folder/'result.json').read_bytes())
        paired=r['ap']
        require(paired==(group>=39),label+' topology')
        expected='two private boards' if paired else 'CP only'
        require(r['image']==SHA and r['isolation']==expected,label)
        if label=='50-refv7-trace':
            require(r['exit']==2 and r.get('shutdown_error') and '0xf5410024' in
                    (folder/'exceptions.log').read_text(),'missing group 50 fault')
        elif label=='125-pig-latch':
            # Operator ended this private AP after a pre-display stall.
            # CP exited when the sideband closed. No final QMP snapshot.
            require(digest(folder/'result.json')=='38d6ff7c8244c67e09e9acff0a74511a68521a63ae2a7377a5dc04913f640e04'
                    and r['exit']==2 and r.get('early_stop')=='AP terminated' and
                    'BrokenPipeError' in r.get('harness_error','') and
                    'R5 cp sideband send failed' in (folder/'exceptions.log').read_text(),
                    label+' incomplete shutdown evidence changed')
        elif label=='112-pipe-release':
            # The CPU abort was captured before QMP readback failed. Keep
            # this failed run in the denominator, without a memory snapshot.
            require(digest(folder/'result.json')=='3ab9cb204c0dfd9cdf7bee4c16a27236b7237e732f487a2354ba4b407ee0ab8d'
                    and r['exit']==-11 and 'memory' not in r and r.get('harness_error')
                    and 'DFAR 0xf3c3ab80' in (folder/'exceptions.log').read_text(),
                    label+' incomplete stop evidence changed')
        else:
            require(r['exit']==0,label+' unexpected CP exit')
        require(r['campaign']=='v0.9-b' and r['board']==('qemu-r5-cp9pair' if paired else
                'qemu-r5-cp9b'),label+' isolation')
        require(r['config'] and r['backup']=='local' and r['pp']['sha256']==PP_SHA,label+' BK4')
        expected_addresses=set(stock)
        if group<94:expected_addresses.discard('0x9139000')
        require(set(r['inputs'])==expected_addresses,label+' input set')
        for addr in expected_addresses:
            data=stock[addr]
            v=r['inputs'][addr]
            require(v['bytes']==len(data) and v['digest']==inputs[addr],label+' loaded '+addr)
        require(all(r[k] is False for k in ('external_exposure','service_emulator')),label)
        ap=r.get('ap_boot',{})
        if paired:
            require(all(ap[k] is False for k in ('external_exposure','service_proxy',
                                               'lens_injection','power_write')),label+' AP isolation')
            require(ap['external_init']==(label=='42-bt-provision'),label+' AP HAL')
            require(digest(folder/'board.sh')==ap['shell'],label+' AP script')
        raw=rows(folder/'cp.tsv')
        # CPU 4 is a separate ARM, with its own vectors and no TCB slot.
        # Cut each board at the first failure of either processor.
        events=before(raw,lambda x:(x[3]=='exception' and x[5] in ('128190','12818c')) or
                      (x[3]=='aux_exc' and x[5] in ('4','c','10')))
        abort=raw[len(events)] if len(raw)>len(events) else None
        tb=before(rows(folder/'blocks.tsv'),lambda x:x[3] in ('128190','12818c') or
                  (abort and abort[3]=='aux_exc' and int(x[0])>int(abort[0])))
        observed={int(x[3],16) for x in tb}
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
        if paired:
            if group>=67:
                cp_slots[label]=slots(events)
                if group>=86:
                    require(not sum(cp_slots[label]['callback_cpu_disagreement']),
                            label+' observer CPU disagrees with MPIDR slot')
                rr,stats=measure(label,events)
                vd_intervals.extend(rr)
                frame_stats[label]=stats
                streams=('ap-bus.tsv','cp-bus.tsv','osal.tsv')
                missing_streams=[name for name in streams if not (folder/name).is_file()]
                if missing_streams:
                    require(bool(r.get('early_stop')) and not any('AppFw' in line for line in
                            (folder/'ap.log').read_text(errors='replace').splitlines()
                            if line.startswith('R5_THREAD ')),label+' unexpected missing traces')
                    camera_flow[label]=dict(not_observed=missing_streams,
                                            reason='trial stopped before AP camera traffic')
                else:
                    camera_flow[label]=summarize(folder,events)
                camera_flow[label]['sequencer_snapshot']=sequence(r.get('memory',{}),image)
                if r.get('harness_error'):
                    camera_flow[label]['harness_error']=r['harness_error']
                if group>=109:camera_flow[label]['sequencer_transitions']=transitions(events)
                if group>=116:
                    zpd_flow[label]=zpd_scan(label,events,exc,r,image)
                if group>=122:
                    manual_flow[label]=manual(folder,exc)
                if group>=124:
                    pig_flow[label]=pig_scan(events,exc,r,folder)
                if group>=92:
                    camera_flow[label]['image_ports']=image_ports(events)
                    camera_flow[label]['slvs_changes']=[
                        x for x in exc.splitlines() if x.startswith('R5CP9 SLVS link=')][:64]
                    camera_flow[label]['hs_lookups']=[x[4:10] for x in of('hs')][:24]
                if group>=94:
                    camera_flow[label]['face_init']={
                        'commands':[x[4:7] for x in of('W') if x[5]=='f359000c'][:24],
                        'unique_block_trace':[hex(pc) for pc in
                            (0x26b05c,0x26b09e,0x7766c8,0x82e4d2,0x26b0ba,0x26b0c6,0x26b106)
                            if pc in observed]}
                    camera_flow[label]['idt_load_and_init']=[x[4:8] for x in of('svc') if
                       x[4] in ('2ef576','2ef582','2ef47c','2ef616','af6748','af6754')][:24]
            chunks,timing=dwell(label,events,r,exc)
            if chunks:
                schedule.extend(chunks)
                durations[label]=timing
            if group in (49,56,58,59,60,62) or (group>=64 and r['elapsed']>=20):
                transactions[label]=chain(folder)
        faults=re.findall(r'(?:DFAR|IFAR) (0x[0-9a-fA-F]+)',exc)
        resumed=collections.Counter()
        for x in of('resume'):
            idx,rem=divmod(int(x[5],16)-TCB-28,88)
            require(rem==0 and idx+1 in tasks,'unexpected task resume slot')
            resumed[idx+1]+=1
        for i in starts:
            require(tasks[i][1]&~1 in observed,label+' missing TB '+str(i))
            all_starts[i].append(label)
        first_tb={int(x[3],16):int(x[0]) for x in tb}
        for i,(task,entry) in enumerate(init):
            phases.append([label,i+1,task,hex(entry),first_tb.get(entry&~1,''),
                           returned[i] if i<len(returned) else ''])
        copy=r.get('local_copy',{})
        loaded=copy.get('digest')==sha(image[0x107f000-0x108000:0x1091470-0x108000])
        vector=zpd_flow.get(label,{}).get('auxiliary',{}).get('only_vector0_changed_to_1384',False)
        source='match' if loaded else ('vector0_1384' if vector else ('different' if copy else ''))
        timer=sum(x[5:7]==['f13a200c','1e'] for x in of('R'))
        launched=[tasks[i][0] for i in starts]
        aptext=(folder/'ap.log').read_text(encoding='utf8',errors='replace') if paired else ''
        history.append([label,r['elapsed'],len(entered),len(returned),len(starts),
                        ','.join(map(str,sorted(set(resumed)-set(starts)))),
                        abort[1] if abort else '', '0x'+abort[4] if abort else '',
                        faults[0] if faults else '','/'.join(map(str,r['irq'])),timer,source,
                        r['executable'],int(paired),ap.get('exit',''),ap.get('executable',''),
                        r.get('early_stop',''),int('R5_THREAD AppFw' in aptext),
                        sum(s.startswith('PCIEIF_') for s in launched),
                        sum(s.startswith('CPAPP_RT') for s in launched),
                        *[int(s in launched) for s in ('CAM_AE','CAM_RELEASE','CAM_CAPTURE','JPEG')],
                        int(0x657172 in observed),int(0x65717c in observed),
                        int(0x151808 in observed),len(of('svc')),r['exit'],
                        r.get('harness_error',r.get('shutdown_error',''))])
        sources.extend(p for p in folder.iterdir() if p.is_file())
    picks=collections.Counter(int(x[5],16) for x in of('pick'))
    require(set(picks)=={0x19d41ac+i*0x878 for i in range(4)},'scheduler slots')
    task_rows=[]
    for i,(task,entry) in tasks.items():
        hits=all_starts.get(i,[])
        single=starts.get(i,[])
        task_rows.append([i,task,hex(entry),hex(TINIB_FN+40*(i-1)),hex(TCB+88*(i-1)),
                          hits[0] if hits else '',len(hits),
                          single[0] if single else '',resumed[i],','.join(hits)])
    require(r['launcher']==digest(HERE/'ram.py'),'launcher changed')
    require(r['harness']==digest(HERE/('pair/boot.py' if paired else 'run.py')),'runner changed')
    for filename,checksum in r['board_source'].items():
        require(checksum==digest(HERE/filename),'board source changed '+filename)
    tag='9pair' if paired else '9b'
    for field,path in [('observer','cp-watch'+tag+'.so'),('executable','qemu-r5-cp'+tag)]:
        require(r[field]==digest(PEER/'out'/path),field+' binary changed')
        sources.append(PEER/'out'/path)
    if paired:
        for k,p in [('executable','qemu-r5-ap9pair'),('plugin','ap-watch9pair.so')]:
            require(ap[k]==digest(PEER/'out'/p),'AP '+k+' changed')
            sources.append(PEER/'out'/p)
        sources.extend([HERE/'pair/seed/virtual.cnf',PEER/'gfx/board.py',PEER/'pcie/build.py',
                        PEER/'pcie/wire.inc',PEER/'runs/joined/guest.dtb',
                        PEER/'runs/joined/guest.json',PEER/'build/dualboard.cpio'])
        sources.extend((HERE/'pair/offline').glob('*.py'))
    # Init 14 holds the two waits. The matching signal helper is reached
    # from the finalizer table. Do not require a synthetic return.
    require(word(0xe7a8d4)==0x151809 and name(0xe7a934)=='UESR_TSK_FINAL','exit table')
    require(image[0x151934-0x108000:][:15]==b'tsk_final begin','exit marker')
    require(word(0x115b7b4)==0xf4430000,'STP unit 4')
    sources.extend(HERE/file for file in r['board_source'])
    sources.extend([Path(__file__),PROOF/'counter-selftest.txt',PEER/'v7/clock.inc',
                    PEER/'v7/boot.py',PEER/'pcie/reference.py'])
    sources.extend(PEER/'v9'/file for file in ('sys.inc','link.inc','bus.inc','audit.py',
                   'factory9.py','cpboard.py','resident.py','watch.c'))
    sources.extend([PEER/'gfx/pad.inc',PEER/'liro.py'])
    sources.extend(PROOF.glob('*-selftest.txt'))
    def rel(path):
        return path.resolve().relative_to(PEER.parents[2]).as_posix()
    manifest={rel(p):digest(p) for p in sorted(set(sources),key=rel)}
    peak=max(history,key=lambda x:x[4])
    summary=dict(campaign='v0.9-b',target='L4',stage1='not passed',groups=len(groups),
                 best_continuous_ap_cp_us=max((d['uninterrupted_observed_us'] for d in durations.values()),default=0),
                 corrected_groups=sorted(k for k,n in groups.items() if n==2),
                 cold_boots=sum(groups.values()),records_with_telemetry=len(history),
                 unexported=['50-refv7'] if missing.is_file() else [],
                 group_budget=128,groups_remaining=128-len(groups),
                 assessment_at=128,assessment_completed=128 if label=='128-tdllv' else None,
                 new_approval_required=len(groups)>=128,previous_reviews=[76,100],
                 dynamic_plugin_cpu_from=86,idt_cold_load_from=94,stage_2_3_4='not started',
                 cp_only=not paired,ap=paired,live_exchange='see transaction ledger' if paired else False,
                 exposure_executor=False,
                 service_emulator=False,required_seconds=600,inputs=inputs,
                 longest_trial_seconds=max(x[1] for x in history),union_count=len(all_starts),
                 unobserved_union=TID_COUNT-len(all_starts),peak_count=peak[4],
                 peak_run=peak[0],final_run=label,host_seconds=r['elapsed'],
                 init_entered=len(entered),init_returns=len(returned),task_ids=len(starts),
                 not_seen_in_final_run=TID_COUNT-len(starts),irq_counts=r['irq'],
                 pick_slot_reads=[picks[k] for k in sorted(picks)],
                 timer30_read_samples=timer,local_copy=source,
                 first_exception=dict(cpu=int(abort[1]),pc='0x'+abort[4],
                                      vector='0x'+abort[5],address=faults[0],
                                      probe_ms=int(abort[0])) if abort else None)
    receipts={}
    png={}
    for tag,run,index,expected in SCREENS:
        data,image=inspect_screen(HERE/'runs'/run,'layer-%03d.bin'%index)
        require(data['gpe_draw'] and data['layer_sha256'].startswith(expected),tag+' GPE')
        receipts[tag]=data
        png[tag+'.png']=image
    from liro import layer
    def hud(n):
        return struct.unpack('<307200H',layer((HERE/'runs/98-image-gates'/('layer-%03d.bin'%n)).read_bytes()))
    on,off=hud(14),hud(15)
    change=[i for i,(a,b)in enumerate(zip(on,off))if a!=b]
    xs=[x%640 for x in change];ys=[x//640 for x in change]
    alpha=[sum((q[y*640+x]&15)!=0 for y in range(96,408)for x in range(84,544))for q in [on,off]]
    require((len(change),min(xs),min(ys),max(xs),max(ys),alpha)==(1467,11,4,88,25,[0,0]),'HUD control')
    delta=dict(images=['hud-on','hud-off'],different_pixels=len(change),
               bounds_inclusive=[min(xs),min(ys),max(xs),max(ys)],
               central_box_half_open=[84,96,544,408],central_nontransparent=alpha)
    return {**png,'hud-delta.json':packed(delta),'screens.json':packed(receipts),'summary.json':packed(summary),
            'transactions.json':packed(transactions),
            'windows.tsv':table(HEADER,schedule),
            'frames.tsv':table(FRAME_HEADER,vd_intervals),
            'frame-counts.json':packed(frame_stats),
            'camera-flow.json':packed(camera_flow),
            'zpd-flow.json':packed(zpd_flow),
            'pig-flow.json':packed(pig_flow),
            'manual-flow.json':packed(manual_flow),
            'startup-path.tsv':table(FRONTIER,frontier(history,camera_flow)),
            'scheduler-slots.json':packed(cp_slots),
            'time.json':packed(durations),
            'tasks.tsv':table(['id','stock_name','entry_raw','entry_slot','tcb',
                               'first_run','boots_seen','final_start_ms','final_resume_reads',
                               'observed_runs'],task_rows),
            'init.tsv':table(['run','order','stock_name','entry_raw','first_tb_ms',
                              'return_marker_ms'],phases),
            'runs.tsv':table(['run','host_s','init_entered','return_markers','task_ids',
                              'resume_without_start','cpu','first_fault_pc','first_fault_address',
                              'irq_cpu0_1_2_3','timer30_samples','arm_copy','board_sha256','ap',
                              'ap_exit','ap_sha256','early_stop','appfw_in_sample','pcieif','cpapp_rt',
                              'cam_ae','release','capture','jpeg','init_wait','passed_wait',
                              'finalizer','service_observations','cp_exit','shutdown_error'],history),
            'hashes.json':packed(manifest)}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true')
    write=p.parse_args().write
    artifacts=review()
    for filename,content in artifacts.items():
        dest=PROOF/filename
        data=content.encode('utf8') if isinstance(content,str)else content
        if write:dest.write_bytes(data)
        else:require(dest.read_bytes()==data,filename+' mismatch')
    print('Evidence '+('written' if write else 'verified')+
          '. See summary.json for stage status.')
