"""Publish and verify the local ILCE-7RM5 4.00 / v0.7 acceptance record."""
from pathlib import Path
import json,sys,shutil,re,struct
from v7.evidence import (BASE,PROOF,VERSION,read,sha,check,assets,verify_session,
                          benchmark,pair,meter)
from v7.firmware import choose
from v6.stream import font as previous_font
import cv2

def write(p,val):
    p.write_text(json.dumps(val,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def copy(src,path):
    if not src.is_file() or src.is_symlink():raise ValueError(src)
    path.parent.mkdir(exist_ok=True,parents=True)
    if src.absolute()!=path.absolute():shutil.copyfile(src,path)
    check(src.read_bytes()==path.read_bytes(),path)

def archive(sid,*,old=False,frames=False):
    check(re.fullmatch(r'r5_\d{6}_\d{6}_[0-9a-f]{6}',sid),sid)
    src=BASE/'sessions'/sid
    out=PROOF/'runs'/sid
    if not (src/'guest.json').is_file():src=out
    check((src/'instance').read_text().startswith('q6_' if old else 'q7_'),'disposable body')
    names='guest.json instance keys.in controls.bin committed power.tsv events.tsv dial.log firmware.json gpe.log'.split()
    names+=['lcd.font'] if old else ['cp-boot.json','cp-graphics.json','cp.jsonl']
    if not old:check(not (src/'lcd.font').exists() and not (src/'cp-fault.log').exists(),src.name)
    if frames:
        names.append('steps.json')
        for row in read(src/'steps.json'):
            for k,folder in [('capture','captures'),('lcd','lcd')]:
                if k in row:
                    check(Path(row[k]).name==row[k] and row[k].endswith('.png'),'frame name')
                    names.append(folder+'/'+row[k])
    for name in names:copy(src/name,out/name)
    return out

def symbols(legacy,current):
    vals={}
    for v in (6,7):
        f='qemu-r5-v'+str(v)
        b=(BASE/'out'/f).read_bytes()
        check(sha(b)==read(BASE/('v%d/version.json'%v))[f],f)
        names=['mp_label','update_optics','ISO AUTO','CP7_APPLY','CP7_OSD']
        vals[f]={k:k.encode() in b for k in names}
        check(list(vals[f].values())==[v==6]*3+[v==7]*2,('board signatures',v))
    check(read(legacy/'guest.json')['v6']['board']==read(BASE/'v6/version.json')['qemu-r5-v6'],'old board')
    check(read(legacy/'guest.json')['ramfs']==read(current/'guest.json')['ramfs'],'same firmware')
    check((legacy/'keys.in').read_bytes()==(current/'keys.in').read_bytes() and
          (legacy/'controls.bin').read_bytes()==(current/'controls.bin').read_bytes(),'same old controls')
    old=(legacy/'lcd.font').read_bytes()
    check(len(old)==73728 and old==previous_font(),'v6 Windows glyphs')
    check(sha(old)=='2a062feccdff163e538ff105d1e1a3b23ad74d47ab2923f13c31b3ffef4d9d0d','ARIALNB identity')
    return dict(signatures=vals,v6_font='Arial Narrow Bold',v6_font_sha256=sha(old),v7_font_file=False)

def trial(tag,catalog):
    check(re.fullmatch(r'[a-f0-9]{8}',tag),tag)
    d=read(PROOF/'trials'/tag/'result.json')
    check(d['pass'] and d['first']=='stock' and all(not step['crc_errors'] for step in d['steps']),tag)
    log=[]
    for x in d['sessions']:
        p=archive(x['id'])
        check(x['body']==(p/'committed').read_text() and not x['bad'] and x['instance']==(p/'instance').read_text(),p)
        r=verify_session(p,catalog)
        check(r['stats']==x['cp'] and r['firmware']==x['fw'],p.name)
        log.append(r)
    return d,log

def deep_sleep(wake):
    check([x['trigger'] for x in wake['resumes']]==['H','lcd'],'two wake inputs')
    steps={x['title']:x for x in wake['steps']}
    for i,ev in enumerate(wake['resumes']):
        first,second=wake['sessions'][i:i+2]
        p,q=[PROOF/'runs'/v['id'] for v in [first,second]]
        check(first['instance']==second['instance']==ev['body'] and
              first['sha']==second['sha'] and ev['frames']>4,'resume identity')
        check('wake body verified' in (q/'power.tsv').read_text() and
              'loaded '+first['body'] in (q/'power.tsv').read_text(),'same saved body')
        check('scr0132_0001 -> scr0039_shutdown' in (p/'events.tsv').read_text(),'automatic sleep')
        check(4 not in (act for act,*_ in struct.iter_unpack('<4i',(p/'controls.bin').read_bytes())),'duplicate OFF')
        k=ev['trigger']
        check(steps['menu-'+k]['screen'].startswith('scr7001') and steps['after-'+k]['words'][4]==5 and
              steps['after-'+k]['words'][6:10]==steps['before-sleep']['words'][6:10]==ev['exposure'],'restored optics')
    fast=wake['quick']
    check(fast['after']>fast['before'] and fast['session']==wake['sessions'][0]['id'] and
          steps['light']['session']==steps['quick-back']['session'] and fast['resume']<4,'standby')
    masks=[steps['cp-'+k]['words'][5] for k in ('visible','hidden','back')]
    diff=wake['visibility']['tv_av_iso_mm']
    check(masks==[7,0,7] and wake['visibility']['restored'] and min(diff[:3])>300 and not diff[3],'LCD toggle')

def modes(main,optics):
    changes=main['sessions']
    check([x['fw'] for x in changes]==['stock','ha483fix','stock'],'firmware picker')
    check(changes[0]['instance']==changes[2]['instance']!=changes[1]['instance'],'isolated profiles')
    power=(PROOF/'runs'/changes[2]['id']/'power.tsv').read_text()
    check('loaded '+changes[0]['body'] in power,'cold restore')
    steps={x['title']:x for x in main['steps']}
    check(steps['live']['sleep']==steps['reloaded']['sleep']==0 and steps['alternate']['sleep']==4,'power save')
    check(steps['reloaded']['words'][6:10]==steps['shutter']['words'][6:10],'lens restore')
    check(steps['fn']['screen']=='scr0135_0001' and steps['menu']['screen'].startswith('scr7001'),'menu')
    check(steps['live']['words'][22]&(1<<24) and not steps['half']['words'][22]&(1<<24),'ISO AUTO half press')
    rate=main['streams'][0]
    check(rate['seconds']>=90 and min(rate['display_fps'],rate['host_fps'])>=15 and
          rate['crc_errors']==0 and rate['max_gap']<.7 and not rate['missing_samples'],'live stream')
    limits=optics['bounds']
    check([r['active'] for r in limits[:4]]==[[426,426],[568,426],[640,360],[640,426]],'aspect')
    check([r['crop'] for r in limits[-2:]]==[1,1] and optics['recovery']['body_unchanged'],'crop restore')
    trials=[s for s in optics['steps'] if s['title'] in ('ae-55','ae-176')]
    check(len(trials)==2 and trials[0]['session']==trials[1]['session'],'same body')
    rows=[json.loads(x) for x in (PROOF/'runs'/trials[0]['session']/'cp.jsonl').read_text().splitlines()]
    pair=[rows[s['words'][29]-1] for s in trials]
    check(pair[0]['request'][:6]==pair[1]['request'][:6] and
          pair[0]['request'][6]<pair[1]['request'][6],'single input')
    for r,test in zip(pair,optics['ae']):
        check(all(r[k]==test[k] for k in ('av','tv','iso')) and 95<test['mean']<145,'CP vs displayed')
    check(pair[0]['tv']!=pair[1]['tv'] and pair[0]['iso']!=pair[1]['iso'],'automatic decision')
    return [{**x,'seq':r['seq'],'input_q16':r['request'][6],'crc':r['crc'],'iso_code':r['iso_code']}
            for x,r in zip(optics['ae'],pair)]

def build(ids):
    check(set(ids)=={'main','optics','wake','enabled','disabled','legacy'},'selection')
    catalog=assets()
    main,one=trial(ids['main'],catalog)
    optics,two=trial(ids['optics'],catalog)
    wake,three=trial(ids['wake'],catalog)
    deep_sleep(wake)
    ae=modes(main,optics)
    a=archive(ids['enabled'],frames=True)
    b=archive(ids['disabled'],frames=True)
    c=archive(ids['legacy'],frames=True,old=True)
    manual=pair(a,b,catalog)
    builds=symbols(c,a)
    check((a/'firmware.json').read_bytes()==(b/'firmware.json').read_bytes(),'identical AP and CP')
    sessions=one+two+three+[manual['enabled']]
    summary={k:sum(r[k] for r in sessions) for k in ['jobs','reads','blits']}
    summary.update(sessions=len(sessions),messages=sum(r['stats']['sent'] for r in sessions))
    bench=benchmark()
    for key,files in [
        ('main','live live-window half home-window alternate-window movie compact-window reloaded'),
        ('optics','ae-55 ae-176 square four-three wide full aps aps-loaded'),
        ('wake','asleep-window quick-back-window after-H-window after-lcd-window cp-visible cp-hidden cp-back cp-visible-window menu-lcd')]:
        for name in files.split():
            name+='.png'
            copy(PROOF/'trials'/ids[key]/name,PROOF/name)
    for f in ('frames1.tsv','live.webm'):copy(PROOF/'trials'/ids['main']/f,PROOF/f)
    cap=cv2.VideoCapture(str(PROOF/'live.webm'))
    n=0
    while cap.read()[0]:n+=1
    cap.release()
    check(n==140,'live recording')
    steps=read(a/'steps.json')
    other=read(b/'steps.json')
    for i,label in [(0,'auto'),(5,'start'),(6,'iris'),(9,'time')]:
        copy(a/'lcd'/steps[i]['lcd'],PROOF/(label+'.png'))
        copy(a/'captures'/steps[i]['capture'],PROOF/(label+'-ap.png'))
        copy(b/'captures'/other[i]['capture'],PROOF/(label+'-disabled.png'))
    legacy=read(c/'steps.json')
    # "NO CARD" blinks. Pick the legacy frame with the *same entire AP
    # surface*, not just matching aperture and shutter settings.
    surface=(a/'captures'/steps[6]['capture']).read_bytes()
    old=next((t for t in legacy if t.get('words',[])[6:9]==steps[6]['words'][6:9]==[560,125,100]
              and (c/'captures'/t['capture']).read_bytes()==surface and
              t['words'][25]==steps[6]['words'][25]),None)
    check(old,'same AP plane for display comparison')
    builds.update(same_ap_png_sha256=sha(surface),old_frame=old['lcd'],current_frame=steps[6]['lcd'])
    copy(c/'lcd'/old['lcd'],PROOF/'legacy.png')
    copy(c/'captures'/old['capture'],PROOF/'legacy-ap.png')
    raw=read(c/'guest.json')
    check(raw['v6']['ap']==choose('stock').ap and raw['kernel']==one[0]['kernel'],'same AP')
    check(meter(c/'captures'/old['capture'])==manual['enabled']['meter'][1],'v6 AP meter')
    result=dict(release='0.7',passed=True,selection=ids,version=VERSION,boards=builds,
                tests=summary,runs=one+two+three,manual=manual,automatic=ae,
                sweep=bench,stream=main['streams'][0],webm_frames=n,
                visibility=wake['visibility'],wake=wake['resumes'],standby=wake['quick'],
                modes=optics['bounds'],adc=optics['recovery'],
                switch=[dict(key=x['fw'],body=x['instance'],saved=x['body']) for x in main['sessions']],
                scope=dict(full_cp=False,isolated_arm_services=True,virtual_sensor=True,
                   simulated_lens=True,storage_card=False,deep_wake='same-body cold boot'))
    if (PROOF/'copy-check.json').is_file():
        report=read(PROOF/'copy-check.json')
        check(all(report[k] for k in ('passed','copy_only','old_unchanged','new_slot_unchanged',
                                      'restored','temporary_slot_removed')),'temporary clone')
        result['standalone_copy_check']=report
    if (PROOF/'imports.json').is_file():
        imports=read(PROOF/'imports.json')
        check(imports['stock_unchanged'] and imports['same_template_reused'] and
              set(imports['v7_identity_rejections'])=={'cp','cpImg','kernel','version'},'image import')
        result['imports']={'profiles':len(imports['images']),'formats':3,'stock_unchanged':True}
    write(PROOF/'checks.json',result)
    template=(BASE/'v7/page.html').read_text('utf8')
    values=dict(success=summary['sessions'],reads=summary['reads'],jobs=summary['jobs'],draws=summary['blits'],
                half=wake['resumes'][0]['seconds'],touch=wake['resumes'][1]['seconds'],
                fast='%.2f'%wake['quick']['resume'],idle=wake['quick']['idle'],enabled=a.name,disabled=b.name,legacy=c.name,
                main=ids['main'],optics=ids['optics'],wake=ids['wake'],scene=two[0]['id'],
                fps=result['stream']['display_fps'],seconds=int(result['stream']['seconds']),host=result['stream']['host'],
                host_fps=result['stream']['host_fps'],shown=result['stream']['shown'],gap=round(result['stream']['max_gap']*1000),
                opaque=f"{manual['opaque']:,}",pixels=f"{sum(manual['pixels'][3]['opaque']):,}",
                jobs_bench=bench[0]['count'],draws_bench=f"{bench[0]['bitmaps']:,}",
                ap=manual['enabled']['reads'],mails=manual['enabled']['stats']['sent'],
                low=ae[0]['seq'],high=ae[1]['seq'])
    text=re.sub(r'@@(\w+)@@',lambda m:str(values[m[1]]),template)
    check('@@' not in text,'template')
    (PROOF/'index.html').write_text(text,encoding='utf8')
    for url in re.findall(r'(?:href|src|poster)="([^"]+)"',text):
        if not url.startswith(('#','https:')):check((PROOF/url.split('#')[0]).is_file(),url)
    write(PROOF/'selection.json',ids)
    print('PASS | v0.7 |',summary,'| opaque pixels',manual['opaque'],'|',PROOF/'index.html')

if __name__=='__main__':
    if len(sys.argv)==7:
        ids=dict(zip(('main','optics','wake','enabled','disabled','legacy'),sys.argv[1:]))
    elif len(sys.argv)==1:
        ids=read(PROOF/'selection.json')
    else:raise SystemExit('proof-v7.py [main-test optics-test wake-test cp-on cp-off v6-session]')
    build(ids)
