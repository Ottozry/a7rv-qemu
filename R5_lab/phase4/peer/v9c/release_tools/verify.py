"""Read-only verification of the local v0.9 bundle with Python 3.10+."""
import argparse,hashlib,json,re,sys
from pathlib import Path
from zipfile import ZipFile

def sha_stream(s):
    h=hashlib.sha256()
    for b in iter(lambda:s.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def digest(f):
    with f.open('rb')as s:return sha_stream(s)
def read(f):return json.loads(f.read_bytes())
def check(flag,note):
    if not flag:raise ValueError(note)

def archive(path,table):
    with ZipFile(path)as z:
        check(sorted(z.namelist())==sorted(table),path.name+' inventory')
        for f,record in table.items():
            check(z.getinfo(f).file_size==record['bytes'],f+' size')
            with z.open(f)as s:check(sha_stream(s)==record['sha256'],f+' archive SHA-256')

def verify(folder,project=None):
    folder=folder.resolve()
    files={}
    for line in (folder/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        checksum,name=line.split('  ',1)
        check(name not in files and re.fullmatch('[0-9a-f]{64}',checksum),name)
        f=(folder/name).resolve()
        check(folder in f.parents and digest(f)==checksum,name+' SHA-256')
        files[name]=checksum
    check({p.relative_to(folder).as_posix()for p in folder.rglob('*')if p.is_file()and
           p!=folder/'SHA256SUMS'}==set(files),'file inventory')
    config=read(folder/'build-inputs.json')
    traces=read(folder/'trace.json')
    check(config['session_source']['sha256']==files['session-source.zip'],'session source')
    archive(folder/'source.zip',config['source'])
    archive(folder/'trace.zip',traces)
    run=config['run']
    print('SHA-256 OK',len(files),'files,',len(traces),'trace members,',len(config['source']),'source members')
    base=f'R5_lab/phase4/peer/v9c/runs/{run}/'
    summary=read(folder/'acceptance.json')
    system=read(folder/'system/system.json')
    check(run==summary['run']==system['name'],'cross-run mix')
    with ZipFile(folder/'trace.zip') as z:
        m=json.loads(z.read(base+'result.json'))
        a=m['ap_boot']
        check(system['result']==traces[base+'result.json']['sha256']==config['session']['result_sha256'],'result digest')
        check(system['board']==m['executable'] and system['ap']==a['executable'],'boards')
        check(not any(m[k]for k in ['service_emulator','external_exposure']),'CP services')
        check(not any(a[k]for k in ['service_proxy','external_exposure','lens_injection','external_init','power_write']),'AP services')
        check('early_stop'not in m and m['exit']==0 and m['elapsed']>=600,'duration')
        # Independently sum contiguous post-AP timer / task windows in the raw trace.
        last=best=span=0
        with z.open(base+'cp.tsv') as f:
            for line in f:
                if b' window 'not in line:continue
                w=line.split()
                if w[3]!=b'window':continue
                t,u=map(int,w[4:6])
                mask=sum(int(x,16)<<(64*i) for i,x in enumerate(w[16:]))
                check(mask.bit_count()==int(w[14]) and 0<u-t<=1500000,'schedule mask / duration')
                if last!=t:span=0
                last=u
                ok=t>=a['start_us'] and sum(map(int,w[6:10]))>0 and min(map(int,w[10:14]))>0 and int(w[14])>=2
                span=span+u-t if ok else 0
                best=max(best,span)
        check(best>=600000000 and best==system['scheduler']['uninterrupted_observed_us'],'schedule continuity')
        lcd=[f for f in z.namelist()if f.startswith(base+'lcd-') and f.endswith('.bin')]
        combined=hashlib.sha256()
        for f in sorted(lcd,key=lambda x:(x.endswith('lcd-000000.bin'),x)):
            b=z.read(f)
            check(len(b)==1024*682*3,f)
            combined.update(b)
        check(len(lcd)==config['session']['samples'] and combined.hexdigest()==config['session']['panel_sha256'],'LCD')
    # Link the derived witnesses to this run, then check causal ordering
    # and optical direction from the retained reports independently.
    for k,want in summary['versions'].items():
        sub='system' if k in ('rpc','system') else 'proof'
        check(files[sub+'/'+k+'.json']==want,'report '+k)
    ex=read(folder/'proof/exposure.json')
    ds=read(folder/'proof/display.json')
    tg=read(folder/'proof/tour.json')
    opt=read(folder/'proof/sensor.json')
    for doc,group in [(ex,'inputs'),(ds,'sources'),(tg,'inputs')]:
        check(doc['run']==run and doc['build']['executable']==m['executable'],'scope')
        for key,want in doc[group].items():
            check(traces[base+key]['sha256']==want,'trace link '+key)
    rpc=read(folder/'system/rpc.json')
    paired=[q for q in rpc['lens']if q['task_to_dma'] and q['ap_matched'] and q['request_edge'] and q['reply_edge']]
    check(len(paired)==system['matched']['lens']>=1 and rpc['run']==run,'AP CP reply')
    check(ex['osd']['ends']==ex['osd']['all_read_and_returned']>=1 and ex['osd']['span_us']>=600000000,'exchange')
    stats=tg['summary']
    check(stats['scans']==stats['expected_hash']==stats['same_field'] and stats['span_s']>=600 and
          not stats['retained_calculated'] and stats['matched_full_and_center']>0,'measuring and scanout')
    glyphs={x['lcd']:x for x in ds['cpir']['pixel_audit']['readings']}
    check(all(glyphs[n]['tv'].split()[0]==value and not glyphs[n]['tv_opaque_different'] for n,value in
          [(32,'1/320'),(44,'1/800'),(51,'1/1000'),(60,'1/320'),(93,'1/250'),(94,'1/320'),(97,'1/320')]),'CPIR')
    check(ds['keys']['power_menu']['lcd_timer_complete'] and ds['result']['recovered'] and
          not ds['result']['blank_after'] and ex['timer']['requests_1800'][-1]['registration_verified'],'menu')
    samples={x['frame']:x for x in opt['pairs']}
    readings={x['adc']['frame']:x['adc']for x in opt['series']}
    for k,(tx,den,frame,settled,sign)in enumerate([(33,800,87,101,1),(49,320,103,113,-1)]):
        e=ex['automatic'][k]
        a=e['cam_ae']
        report=e['ap_receipt']
        programmed=e['device']['first_post_decision']
        check(readings[frame]['host_us']<a['us']['publish']<=a['us']['converted_input']<report['event']['done'] and
              a['signed_correction']*sign>0 and report['sender_and_model'] and report['event']['denominator']==den and
              programmed['tx']==tx and programmed['adc']==frame+6 and
              sign*(samples[settled]['mean']-samples[frame]['mean'])<0 and
              readings[settled]['lux_q12']==readings[frame]['lux_q12'] and
              readings[settled]['pan']==readings[frame]['pan']==0,'auto '+str(k))
    m_ex=ex['manual'][0]
    check(m_ex['command']['accepted_arg_matches'] and m_ex['command']['arg']==1 and m_ex['response']['ap_done'] and
          readings[139]['pan']==readings[203]['pan'] and readings[141]['agd']==readings[143]['agd'] and
          readings[141]['lines']>readings[143]['lines'] and samples[139]['mean']>samples[203]['mean'],'dial')
    print('RPC',len(paired),'OSD',ex['osd']['ends'],'DMA pairs',len(samples),'LCD',stats['scans'],'AE',stats['calculated'])
    check(system['pass_system'] and all(system['checks'].values()),'system')
    check(summary['checks'] and all(v is True for v in summary['checks'].values()),'acceptance')
    print(run,'four CP cores,',round(best/1e6,3),'s continuous after AP,',len(lcd),'RGB frames')
    if project:
        project=project.resolve()
        members={**config['source'],**config['external_inputs'],**traces}
        for name,v in members.items():
            f=(project/name).resolve()
            check(project in f.parents and digest(f)==v['sha256'],name)
        for name,expected in config['observed_binaries'].items():
            check(digest(project/'R5_lab/phase4/peer'/name)==expected,name)
        print('Live project match',len(members),'files plus four binaries')
    print('v0.9 PASS',', '.join(summary['checks']),'| no boot')

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--project',type=Path)
    a.add_argument('--folder',type=Path,default=Path(__file__).resolve().parent)
    args=a.parse_args()
    try:verify(args.folder,args.project)
    except (ValueError,OSError,KeyError)as error:
        print('FAIL',error,file=sys.stderr);sys.exit(1)
