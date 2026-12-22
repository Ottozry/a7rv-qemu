"""Collect only verified, existing guest output. Does not start or change a camera."""
from pathlib import Path
from hashlib import sha256
from PIL import Image
import json, re, shutil
import numpy as np
from stock import HERE, check, digest
from body_store import directory,decode
from rotary_proof import verify

logs=HERE/'sessions'
out=HERE/'proof/v5'
out.mkdir(exist_ok=True)
def read(path):
    return json.loads(path.read_bytes())
cold=read(directory('qa_414532e4')/'acceptance.json')
pref=read(directory('prefs_bd9e6fad')/'preferences.json')
dial=logs/'r5_261222_154605_aa84f2'
touch=logs/'r5_261222_154727_949f12'
mode=logs/'r5_261222_154801_18113a'
expected='5eeab473ef2aa9270034006a4e3d1fdbcf85d515ffb0a567529ebb34e20c9092'
check(read(HERE/'build/v5.json')['sha256']==expected,'build id')
check(digest(HERE/'out/qemu-r5-v5')=='b4184a55d94be3af22d78fe530cc6bccd3060e7d24a4df5deee89238cbeb555f','board')
check(digest(HERE/'build/v5.cpio')==expected,'carrier')
seen={}
def session(p):
    if p.name in seen:return
    meta=read(p/'guest.json')
    check(meta['kernel']=='bdb129ad6806e3e33f1a1b9c094c0c97c4940bdea7aa9c09cef18f02e4012e66','4.00 kernel')
    check(meta['ramfs']==expected and meta['exit_code']==0 and meta['stop_requested'],p.name)
    check(not meta['panic'] and not meta['observations']['exception'],p.name)
    check(meta['command'][meta['command'].index('-nic')+1]=='none','offline')
    check(meta['log_sha256']==digest(p/'guest.log'),p.name+' log')
    seen[p.name]=dict(log=meta['log_sha256'],seconds=meta['seconds'])
def capture(name,p,file,code):
    session(p)
    f=p/'captures'/file
    with Image.open(f) as im:
        check(im.size==(640,480) and im.mode=='RGBA',file)
        a=np.asarray(im).astype('<u2')//17
        b=((a[:,:,0]<<12)|(a[:,:,1]<<8)|(a[:,:,2]<<4)|a[:,:,3]).astype('<u2')
    h=sha256(b.tobytes()).hexdigest()
    check(h.startswith(code) and h in (p/'gpe.log').read_text('utf8',errors='ignore'),file)
    shutil.copyfile(f,out/(name+'.png'))
    return h
check(cold['pass'] and len(cold['boots'])==5,'cold test')
archived=directory(cold['instance'])/('before-reset-'+cold['boots'][-1]['session']+'.bin')
check(sha256(decode(archived.read_bytes())).hexdigest()==cold['boots'][-2]['sha256'],'reset archive')
for i,boot in enumerate(cold['boots']):
    p=logs/boot['session']
    serial=(p/'guest.log').read_text('utf8',errors='ignore')
    check('R5_UPM_OFF factor=7 type=1c next=21 rc=0' in serial and
          '-> scr0039_shutdown' in serial and 'R5_BODY_SYNC rc=0' in serial,'off')
    check('keys=348' in serial and (p/'committed').read_text()==boot['sha256'],'persistence')
    if i in (0,4):
        check('loaded factory' in (p/'power.tsv').read_text() and
              'R5_SETUP_RETAINED app=0 upm=0' in serial,'factory/confirmed setup')
    if i in (1,2,3):
        check('loaded '+cold['boots'][i-1]['sha256'] in (p/'power.tsv').read_text(),'readback')
        check('scr0039_boot -> rep_boot' in serial and 'scr0099_0001' not in serial,'wizard')
        check((p/'keys.in').read_bytes()==b'm','manual menu only')
for step in cold['steps']:
    step['scanout']=capture(step['label'],logs/step['session'],step['capture'],step['frame'])
check(len({s['scanout'] for s in cold['steps'] if s['label'].startswith('retained-') or s['label']=='26M'})==1,'26M')
check(cold['steps'][2]['scanout']==cold['steps'][-1]['scanout'],'60M')
shutil.copyfile(logs/cold['boots'][0]['session']/'26M.png',out/'window.png')
verify(dial)
rotary=read(dial/'rotary-proof.json')
for item in read(dial/'rotary.json'):
    if item['label'] in ('M/2/+1/1','M/2/-1/1'):
        capture('ev-up' if '+' in item['label'] else 'ev-back',dial,item['image'],item['hash'])
tp=read(touch/'touch-test.json')
check(tp['passed'] and len(tp['events'])==16,'touch')
for s in tp['captures']:capture('touch-'+s['name'],touch,s['file'],s['code'])
check(len({s['keys'] for s in tp['captures']})==1,'touch only')
with Image.open(out/'touch-tap.png') as tap, Image.open(out/'touch-drag.png') as drag:
    a,b=np.asarray(tap),np.asarray(drag)
    check(not np.array_equal(a[271:404,63:360],a[55:188,63:360]) and
          np.array_equal(a[271:404,63:360],b[55:188,63:360]),'touch displacement')
session(mode)
positions=read(mode/'detents/progress.json')
check(len({s['marker'] for s in positions if len(s['label'])==2})==15,'modes')
serial=(mode/'guest.log').read_text('utf8',errors='ignore')
edges=re.findall(r'R5_CONTACT code=(\w+) state=(\d) rc=0',serial)
check(edges[-4:]==[('1f1','1'),('a7','1'),('a7','0'),('1f1','0')],'S1/S2')
check('R5_BODY_SYNC rc=0' in serial and (mode/'committed').is_file(),'close')
shutil.copyfile(mode/'detents/shutter.png',out/'shutter.png')
check(pref['pass'],'preference check')
for s in pref['steps']:s['scanout']=capture(s['label'],logs/s['session'],s['png'],s['frame'])
f={s['label']:s['frame'] for s in pref['steps']}
check(f['rotation-default']=='ec4ce458cc44598f' and
      f['rotation-reversed']==f['reversed-cold']==f['reversed-after']=='146e398e31030cf7','Av/Tv')
check(f['ntsc-before']=='19ddb0f746b5a848' and f['pal-after']=='942f72519fbebbaa','PAL')
boots=list(dict.fromkeys(s['session'] for s in pref['steps']))
check(len(boots)==3,'preference boots')
prior='factory'
for name in boots:
    p=logs/name
    serial=(p/'guest.log').read_text('utf8',errors='ignore')
    check('loaded '+prior in (p/'power.tsv').read_text(),name+' readback')
    check('-> scr0039_shutdown' in serial and 'R5_BODY_SYNC rc=0' in serial,name+' off')
    prior=(p/'committed').read_text()
region=read(directory('region_8e388f47')/'region.json')
check(region['pass'] and region['initial']==prior and len(region['boots'])==2,'PAL copy')
for step in region['steps']:
    step['scanout']=capture(step['label'],logs/step['session'],step['png'],step['frame'])
g={s['label']:s['frame'] for s in region['steps']}
check(g['return-pal']==f['pal-after'] and g['return-ntsc']==f['ntsc-before'],'back to NTSC')
for boot in region['boots']:
    p=logs/boot['session']
    session(p)
    serial=(p/'guest.log').read_text('utf8',errors='ignore')
    check('loaded '+prior in (p/'power.tsv').read_text(),'NTSC readback')
    check('-> scr0039_shutdown' in serial and 'R5_BODY_SYNC rc=0' in serial,'NTSC off')
    prior=(p/'committed').read_text()
    check(prior==boot['digest'],'NTSC commit')
check(len(seen)==13,'release sessions')
report=dict(boot=expected,qemu=digest(HERE/'out/qemu-r5-v5'),sessions=seen,cold=cold,settings=pref,return_to_ntsc=region,
            dials=rotary,touch=tp,controls=dict(session=mode.name,edges=edges,positions=positions))
(out/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('PASS',len(seen),'guest sessions and',len(list(out.glob('*.png'))),'screens')
