"""Correlate physical key edges, original scanouts and a single virtual
frame-size event. The raw frames are guest pixels. No screen emulation here."""
from pathlib import Path
import json
import re

import panel_proof as pp
import stock
from stock import check, digest

D=Path(__file__).resolve().parent
CASES={'resolution':'dial','measure0':'field0','measure1':'field1'}
PREFIX='dddddeexdeemldrdddddedeuuuueddde'
SUFFIX={'resolution':'ueemmm2medddedemmmedddeuemddeeuuuemvmdedeuememededeumuedddemi1mddeueuuuuu',
        'measure0':'emmmddddedemmedeuuuuu','measure1':'ue'}
PINS={
    'resolution':{
        20:'4e5bce87722cd15d',21:'61eb7e4527716a4f',23:'994a97a34e5990c0',28:'52db5635af1265e9',
        31:'e3e77e8c49f1fd9e',32:'b858e4206a6b98f9',34:'637fc3660b7b95e0',38:'6bcf74abbc15eaec',
        40:'dec54a719dd7efde',45:'b858e4206a6b98f9',47:'9fa978cfd81e1236',49:'970c440110da0f58',
        55:'a6609f75cacaa1b8',60:'6168e78a7c69c0bb',61:'ba0499e7f7cc7153',62:'3c4463777a4b63f6',
        66:'c4379f06c98a7cea',68:'86f7edc13546c7c1',69:'5f6b493282394d17',71:'bcdc63e54f5c130a',
        73:'1b25204fc5884425',75:'49f3f7923dbeaa6f',78:'4d31cc7bf5cba4d3',79:'3ee95f070567f8de',
        84:'bcdc63e54f5c130a',92:'eabb6f4272ab67a5',95:'689710f8ec073bf4',100:'4e5bce87722cd15d',
        105:'ef4df7f71654a97b'},
    'measure0':{32:'b0b99560f7b112c5',33:'c7202e861a43366f',35:'05b6837337f11dc0',
                41:'d8f76aab869fbfc3',43:'8fac14fa169489c6',44:'24105d9dd96d879c',53:'c3effc9fa9cd4714'},
    'measure1':{32:'b858e4206a6b98f9',34:'637fc3660b7b95e0'}}
SHOOT26='ef4df7f71654a97bb8e4d229669c1be87be8a65a1eed285514ca6d9d1f493776'

def frames(d):
    presses=0
    scan={}
    for line in (d/'gpe.log').read_text(errors='replace').splitlines():
        if line.startswith('KEY_DOWN '):presses+=1
        if m:=pp.FRAME.match(line):scan.setdefault((presses,m[3]),int(m[1]))
    return scan

def fast_path(d,text):
    scan=frames(d)
    check('scr7001_1003' in text and 'R5_OSD_SWAP' in text and
          (d/'keys.in').read_text('ascii')==PREFIX+SUFFIX['resolution']
          and 1==scan.get((0,pp.LANGUAGE),-1)<scan.get((15,SHOOT26),-1)<scan.get((105,SHOOT26),-1),
          'full 3/57 before and after changing settings')

def annotated(d,pins,export,publish):
    scan=frames(d)
    found={}
    for seq,pin in pins.items():
        f,=(d/'readbacks').glob(f'{seq:03}_*.raw')
        raw=f.read_bytes()
        sha=pp.signature(raw)
        check(sha.startswith(pin) and (seq,sha) in scan,(d.name,seq,'frame or key index'))
        check(export(raw,f'{d.name}/{seq:02}',publish)==sha,(d.name,seq,'encoding'))
        found[seq]=dict(source=f.relative_to(D).as_posix(),sha256=sha,scanout=scan[seq,sha])
    return found

def compare(dial,sessions,check_launch,export,publish):
    rows={}
    cfg=lambda k:json.loads((D/'build'/(k+'.json')).read_bytes())
    ref=cfg('dial')
    for n,profile in CASES.items():
        d=D/'runs'/n
        data=dial if profile=='dial' else stock.audit(profile)
        dev=cfg(profile)
        check(data['programs']==dial['programs'] and data['desktop']==dial['desktop'] and
              data['kernel']==dial['kernel'] and data['av_camera']==dial['av_camera'],n+' guest')
        check({k for k in ref['devices'].keys()|dev['devices'].keys() if
               ref['devices'].get(k)!=dev['devices'].get(k)}==({'simulation/osd'} if profile!='dial' else set())
              and ref['init_sha256']==dev['init_sha256'],n+' independent variable')
        text=(d/'guest.log').read_text(errors='replace')
        event=None if profile=='dial' else int(n[-1])
        emitted=re.findall(r'R5_IMAGER_PROBE src=90030001 dst=80020002 event=2054 bytes=12 value=(\d) rc=0',text)
        check(emitted==([] if event is None else [str(event)]) and
              text.count('R5_IMAGER_PROBE')==len(emitted),n+' virtual sensor event')
        check(('FACTOR_CAM_SET_APSC_MODE_AUTO_LENS_APSC_MSG' in text)==(event!=0),n+' crop warning')
        check(json.loads((d/'guest.json').read_bytes())['peer_profile']==profile,n+' profile')
        s=sessions[n]=check_launch(n,data)
        check(s['keys']==PREFIX+SUFFIX[n],n+' scripted input')
        rows[n]=dict(profile=profile,ramfs=data['ramfs'],osd=dev['devices']['simulation/osd'],event_2054=event,
                     frames=annotated(d,PINS[n],export,publish))
    def raw(k,n='resolution'):
        return (D/rows[n]['frames'][k]['source']).read_bytes()
    check(all(raw(k)==raw(k,'measure1') for k in (32,34)) and raw(32)!=raw(32,'measure0'),'crop effect')
    check(raw(20)==raw(100)!=raw(23) and raw(32)==raw(45)!=raw(55),'photo restore and reopen')
    check(raw(71)==raw(84)!=raw(79) and raw(68)!=raw(92),'8K restore and reopen')
    return rows
