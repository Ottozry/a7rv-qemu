"""Proof specific to the virtual full-frame profile. Only operates on saved runs."""
from pathlib import Path
from PIL import Image
import re,json
import stock,camera,panel_proof,imager_proof
from stock import digest,check

HERE=Path(__file__).resolve().parent
OUT=HERE/'proof'
CN='r5_261222_104209_02884b'
ZH='r5_261222_104601_c61701'
AREA='r5_261222_105043_55021a'
VIEWS={'r5_261222_104102_8b574c':'cn','r5_261222_105245_38f269':'en'}
LANGS={'fullhant':'zh','fullenglish':'en'}
STARTS=['r5_261222_105339_dea127','r5_261222_105420_032877','r5_261222_105501_44141d','r5_261222_105542_c5a4cd']
RESET=['r5_261222_110006_02bb0e','r5_261222_110101_143aac']
IDLE='r5_261222_105805_159651'
ROTARY='r5_261222_105623_e558c2'
DIAL_FRAMES={'photo-menu':'d4b3a74c881c51b6','auto-again':'24105d9dd96d879c'}
PINS={15:'c3effc9fa9cd4714',20:'b118a9745c81b000',23:'fbec2ae9b730c29c',32:'b858e4206a6b98f9',
      34:'637fc3660b7b95e0',37:'b41deafa7da31605',45:'e9f918f0eb71e7bb',54:'b0b99560f7b112c5',
      55:'c7202e861a43366f',57:'05b6837337f11dc0',65:'b118a9745c81b000',70:'c3effc9fa9cd4714'}
SEQUENCE='dddddeexdeemldrdddddeueuuuuedddeueemmddddeddeuuuuedddeemmmddddeueuuuuu'

def read(p):return json.loads(p.read_bytes())
def path(name):return HERE/('sessions' if name.startswith('r5_') else 'runs')/name

def dynamic(publish,export,session=AREA,folder='area'):
    d=path(session)
    text=(d/'guest.log').read_text(errors='replace')
    keys=(d/'keys.in').read_text()
    check(keys==SEQUENCE and keys==(path('firstarea')/'keys.in').read_text(),'APS-C controls')
    check('FACTOR_CAM_SET_APSC_MODE_AUTO_LENS_APSC_MSG' in text,'stock camera crop warning')
    modes=re.findall(r'R5_AREA_READ reg=2cf027d width=1 value=(\d)',text)
    packet=re.findall(r'R5_AREA seq=(\d+) reg=2cf027d size=1 mode=(\d) event=2054 field=(\d) rc=0',text)
    check(modes==list('1021') and [(m,a)for _,m,a in packet]==[('1','0'),('0','1'),('2','0')]
          and len(packet)==text.count('R5_AREA seq='),'mode feedback')
    rows={}
    scan=imager_proof.frames(d)
    reference=imager_proof.frames(path('firstarea'))
    samples=read(d/'area/progress.json')
    check([p['keys']for p in samples]==[12,*PINS],'area capture order')
    for row in samples:
        k=row['keys']
        p=d/'area'/f'{k:02}.raw'
        sha=export(p.read_bytes(),f'{folder}/{k:02}',publish)
        check((k,sha) in scan and sha==row['sha256'],('actual display',k))
        if k!=12:
            index=reference[k,sha]
            ref,=(path('firstarea')/'frames').glob(f'{index:03}-*.raw')
            check(sha.startswith(PINS[k]) and ref.read_bytes()==p.read_bytes(),('area repeat',k))
        else:
            check(sha[:16] in camera.HOME_CODES['cn'][2:],'area home')
        window=p.with_suffix('.png')
        with Image.open(window) as im:
            check(im.width>=800 and im.height>=510,'native screenshot')
            im.verify()
        if publish:(OUT/folder/f'window-{k:02}.png').write_bytes(window.read_bytes())
        rows[k]=dict(keys=k,scanout=scan[k,sha],sha256=sha,source=p.relative_to(HERE).as_posix(),
                     seconds=row['sec'],desktop_sha256=digest(window))
    for k,a,n in [(32,'measure1',32),(34,'measure1',34),(54,'measure0',32),(55,'measure0',33)]:
        original,=(path(a)/'readbacks').glob(f'{n:03}_*.raw')
        check(digest(original)==rows[k]['sha256'],('independent comparison',k))
    check(rows[20]['sha256']==rows[65]['sha256'] and rows[15]['sha256']==rows[70]['sha256'],'round trip')
    return dict(session=session,keys=keys,setting='0x02cf027d',values=list(map(int,modes)),
                feedback=[dict(swap=int(i),mode=int(m),field=int(a))for i,m,a in packet],frames=rows)

def verify(publish,r,launch,export,pages,rotary,idle,restart):
    inputs=stock.audit('full')
    check(inputs['programs']==r['inputs']['programs'] and inputs['desktop']==r['dial_inputs']['desktop'],'full inputs')
    sessions=r['sessions']
    for name in [CN,ZH,AREA,*VIEWS,*LANGS,*STARTS,*RESET]+[n for n in [IDLE,ROTARY] if n]:
        d=path(name)
        check(read(d/'guest.json')['peer_profile']=='full',('wrong profile',name))
        sessions[name]=launch(name,inputs)
        if name not in STARTS+RESET[:1]:
            text=(d/'guest.log').read_text(errors='replace')
            check('R5_AREA seq=40 reg=2cf027d size=1 mode=1 event=2054 field=0 rc=0' in text,name+' sensor')
        if name in LANGS:
            target=LANGS[name]
            s=sessions[name]
            check(s['keys']==camera.GUIDES[target][0]+'ldr',name+' controls')
            check(s['display_proof']['locale']=={'zh':'zh-Hant','en':'en'}[target],name+' language')
    starts=[]
    for n in STARTS:
        d=path(n)
        x=read(d/'startup.json')
        frames=imager_proof.frames(d)
        check((d/'keys.in').read_bytes()==b'du' and x['ok'] and x['session']==n
              and x['u']==panel_proof.LANGUAGE!=x['d'] and
              frames[0,x['u']]<frames[1,x['d']]<frames[2,x['u']],n+' arrows')
        starts.append(dict(session=n,language_s=x['language_s']))
    info=dict(inputs=inputs,starts=starts,area=dynamic(publish,export),windows=[])
    for n,key,base in [(CN,'cn','cn_pages'),(ZH,'zh','pages')]:
        info[key]=pages(publish,n)
        diff=[p['page']for p,old in zip(info[key],r[base]) if p['sha256']!=old['sha256']]
        check(diff==[2,3],(key,'page differences',diff))
        check(info[key][2]['sha256'].startswith(camera.PHOTO_FULL[key]),key+' photo')
    for n,locale in VIEWS.items():
        d=path(n)
        samples={e['phase']:e for e in read(d/'qt-test.json')}
        check(samples['shooting']['code']==camera.PHOTO_FULL[locale]==samples['paused']['code']
              ==samples['back']['code']!=samples['changed']['code'],locale+' full desktop')
        check((d/'keys.in').read_text()==camera.GUIDES[locale][0]+'ldrdu',n+' controls')
        png,=(d/'captures').glob('*.png')
        ref=path(CN)/'pages/03.raw' if locale=='cn' else next((path('fullenglish')/'readbacks').glob('010_*.raw'))
        with Image.open(png) as im:
            check(im.mode=='RGBA' and im.size==(640,480) and im.tobytes()==camera.rgba(ref.read_bytes()),'full F12')
        if publish:
            for name in samples:
                (OUT/f'full-{locale}-{name}.png').write_bytes((d/f'window-{name}.png').read_bytes())
        info['windows'].append(dict(session=n,lang=locale,screen=digest(d/'window-shooting.png'),
             capture=digest(png),language_seconds=samples['language']['elapsed'],menu_seconds=samples['menu']['elapsed']))
    if ROTARY:info['rotary']=rotary(publish,ROTARY)
    if IDLE:info['idle_seconds']=idle(IDLE)
    if RESET:info['restart']=restart(RESET,'full-restart.png',publish)
    return info
