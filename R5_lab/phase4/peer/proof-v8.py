"""Freeze selected diagnostic images and bounded protocol excerpts from disposable bodies.
Run in peer after v8.accept. No user camera, screenshots or tests are triggered.
"""
import json,sys,shutil,hashlib,re
from pathlib import Path
from v8.accept import ROOT,check,records
from v8.photos import Photos
from body_store import directory

out=ROOT/'proof/v8'
result=json.loads((out/'result.json').read_bytes())
lms=result['lms_playback']
raw=result['raw_playback']
def save(name,relative,target):
    src=ROOT/'sessions'/name/relative
    dest=out/target
    dest.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(src,dest)
def frame(name,idx,target):
    meta=json.loads((ROOT/'sessions'/name/'steps.json').read_bytes())[idx]
    source='lcd/'+meta['lcd'] if meta.get('lcd') else 'captures/'+meta['capture']
    save(name,source,target+'.png')

def evidence(name,tag):
    d=ROOT/'sessions'/name
    # Also preserve the inputs for an offline recheck after session rotation.
    check(re.fullmatch(r'r5_[0-9]{6}_[0-9]{6}_[a-f0-9]{6}',name),'session id')
    archive='replay-data/'+name+'/'
    for f in ('instance','firmware.json','sd-synced','off','committed','steps.json',
              'power.tsv','events.tsv','guest.log','gpe.log','dial.log','shutter.jsonl',
              'capture.jsonl','card.jsonl','storage.jsonl','sdf.jsonl'):
        if (d/f).is_file():save(name,f,archive+f)
    for p in (lms,raw):
        if p['reboot']!=name:continue
        for page in p['pages']:
            lcd='lcd/'+page['frame']
            save(name,lcd,archive+lcd)
    logs=out/'events'
    logs.mkdir(exist_ok=True)
    check((d/'instance').read_text().strip().startswith('q8_'),'expected test body')
    log=[]
    for short,pat in [
          ('power.tsv',r'\b(slot1 |saved |loaded |cp7 RTOS)'),
          ('events.tsv',r'open screen:'),
          ('guest.log',r'R5_SD8 \d+ (YC prefetch|Fsys_Mount|RTC read=|S1 AP|S2 AP|S2 model|AP clock|photo seq|raw seq|capture seq|sidb |ARW view|playback (select|ReadStillImage|read)|snapshot )|Caution \['),
          ('dial.log',r'AP8 (capture_inhibit=|shutter_inhibit=|set_jpeg_size=|read_still_result=|2602980 )'),
          ('gpe.log',r'^SD8_(EXPOSE|POOL|JPEG|VDF|REPLAY|YC)|LINK_DECLINED|LINK_DMA_SUM|LINK_SUM |IM_SUM ')]:
        log.append('\n['+short+']')
        log.extend(l for l in (d/short).read_text('utf8',errors='replace').splitlines() if re.search(pat,l))
    (logs/(tag+'.txt')).write_text(name+'\n'+'\n'.join(log)+'\n',encoding='utf8')
    for file in ('shutter.jsonl','capture.jsonl','card.jsonl','storage.jsonl','sdf.jsonl'):
        if (d/file).is_file():save(name,file,'events/'+tag+'-'+file)
def freeze_main():
    for name,tag in [(lms['capture'],'jpeg'),(lms['reboot'],'jpeg-play'),(raw['capture'],'raw'),
                     (raw['reboot'],'raw-play'),(result['raw']['files'][0]['session'],'pair')]:
        evidence(name,tag)
    for i,x in enumerate('LMS'):
        frame(lms['capture'],[6,19,32][i],'live-'+x)
        frame(lms['capture'],[8,21,26][i],'menu-'+x)
        frame(lms['reboot'],[7,5,3][i],'play-'+x)
    frame(raw['capture'],2,'live-raw')
    for key in ('play-1','play-2','return','card'):
        save(raw['reboot'],key+'-window.png',key+'-window.png')
    for group,record in [('LMS',lms),('ARW',raw)]:
        origin=Photos(directory(record['body'])/'slot1.r5sd')
        dst=out/'samples'/group
        dst.mkdir(parents=True,exist_ok=True)
        for item in origin.items:
            path=origin.export(item,dst)
            check(path.name==item.split('/')[-1],'unexpected name collision')
            print(path.name,path.stat().st_size)
        del origin
    check(hashlib.sha256((ROOT/'out/scene8.png').read_bytes()).hexdigest()==result['sizes']['source']['sha256'],'test chart')
    shutil.copyfile(ROOT/'out/scene8.png',out/'samples/scene8.png')
    print('PASS 5 exposures, 6 original files, local LCD frames, media logs')

def freeze_return(session):
    check(re.fullmatch(r'r5_[0-9]{6}_[0-9]{6}_[a-f0-9]{6}',session),'return session')
    src=ROOT/'sessions'/session
    body=(src/'instance').read_text('ascii').strip()
    check(re.fullmatch(r'q8_[a-f0-9]{8}_ret[a-z0-9]{1,9}',body),'return test body')
    prior='slot1 loaded '+raw['digest']
    check(prior in (src/'power.tsv').read_text('utf8'),'return test source')
    evidence(session,'return')
    target=out/'samples/return'
    target.mkdir(parents=True,exist_ok=True)
    card=Photos(directory(body)/'slot1.r5sd')
    key='/DCIM/100MSDCF/DSC00003.ARW'
    check(card.export(key,target).name=='DSC00003.ARW','return name collision')
    steps=json.loads((src/'steps.json').read_bytes())
    for s in steps:
        check(re.fullmatch(r'[a-z0-9-]+[.]png',s['lcd']),'lcd name')
        save(session,'lcd/'+s['lcd'],'replay-data/'+session+'/lcd/'+s['lcd'])
    for stage in ('disp-3','halfpress','captured','card'):
        file=stage+'-window.png'
        save(session,file,'return/'+file)
    print('PASS return to shutter',session,card.card.file_hash(key))

if __name__=='__main__':
    if len(sys.argv)==1:freeze_main()
    elif len(sys.argv)==3 and sys.argv[1]=='--return':freeze_return(sys.argv[2])
    else:raise SystemExit('expected no arguments or --return SESSION')
