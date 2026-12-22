"""Verify original boot inputs, guest logs, physical keys and display readbacks.
No guest is started. --publish also exports lossless review images and JSON.
"""
import argparse
import hashlib
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from PIL import Image
import camera
import pageid
import panel_proof
import stock
import wait_proof
import imager_proof
import full_proof as full
from peer_profiles import DIALS,LINKS,BODY,VENDOR_INIT,ALL_FILES,EXTRA_DRIVERS
from stock import check,digest
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/'boot'))
from evidence import findings
OUTPUT=D/'proof'
PAGES='r5_261222_082933_d150b0'
DIAL_PAGES='r5_261222_091908_af1651'
CN_PAGES='r5_261222_094511_3cc1ee'
DIAL_TRACE='contacts'
TRIAL='practice'
ROTARY='r5_261222_092338_0494a5'
DIAL_STARTS=['r5_261222_092534_8b5031','r5_261222_092613_3bab18','r5_261222_092653_dc11f5',
             'r5_261222_092732_7dfeea']
DIAL_RESET=['r5_261222_092819_246fae','r5_261222_092858_fecc95']
DIAL_VIEW=[('r5_261222_093003_61acab','en'),('r5_261222_094921_d8fca2','cn')]
DIAL_IDLE=['r5_261222_093105_c7a8e9']
ZH='r5_261222_083426_2063fa'
EN='r5_261222_083858_192c1a'
IDLE='r5_261222_084407_d1a231'
RESET=['r5_261222_085145_6294e5','r5_261222_085226_01f162']
STARTS=['r5_261222_083533_93cd92','r5_261222_083613_287f04','r5_261222_083653_d75b28',
        'r5_261222_083732_f93695','r5_261222_083812_b8c4a1']
DIAGNOSTIC=['ratio','zh','powerpage','playback','tour','detail']
KEYS={
    'ratio':{1:'language',7:'standby',10:'home-en',18:'photo-en',20:'ratio-32',23:'ratio-choice',
             24:'ratio-169',25:'ratio-checked',28:'ratio-back',34:'jpeg',39:'help',42:'fn',57:'burst',61:'burst-return'},
    'zh':{13:'home',22:'shooting',28:'video-60',33:'video-120',34:'video-checked',38:'video-back'},
    'powerpage':{28:'version',40:'sleep',48:'sleep-off',49:'sleep-checked'},
    'playback':{13:'no-card',14:'my-menu',28:'add',38:'added',46:'my-sq',48:'sq-60',49:'sq-30',
                52:'sq-exit',56:'sq-checked',59:'sq-back',76:'my-menu-back'}
}
PIN={
 'ratio-32':'c91a27fc3a468657aff8dc17c25faaabfc41fce337e7249a1ee7ed6ed20c9e21',
 'ratio-169':'1824a5f922eda0ae35aecf85f9823eac1a472117476c8d7b60334482fb412641',
 'ratio-checked':'4e6da6fe0575373e6ab6e12fe77caf2d0a69d5be11a74b59504f4a9ff6d75508',
 'video-60':'2584600f0bb5d25749862ae3ac11af448d3ad4acec0eb23e5971f3871ec70db6',
 'video-120':'5a523c7b44ca767eb06513a8e8a471f5906884b93a4a9d29bb74f5e9886f8a10',
 'video-checked':'a91f6f77bda269e7b4dc864ced8749a29b8a430524625714d581239f0246740d',
 'version':'4dc34353e933bbe60c63fd627a743ffee000de3dba8fdbb58aa1adcf2f3ac2f5',
 'shooting':next(h for h,v in panel_proof.SHOOT.items() if v=='zh-Hant'),
}
def read(p):return json.loads(p.read_bytes())
def lines(p):return p.read_text(encoding='utf8',errors='replace')
def path(n):return D/('sessions' if n.startswith('r5_') else 'runs')/n
def check_launch(n,inputs,*,boot_only=False):
    d=path(n)
    j=read(d/'guest.json')
    text=lines(d/'guest.log')
    check(digest(d/'guest.log')==j['log_sha256'] and digest(d/'guest.dtb')==j['dtb'],n+' trace')
    check(j['exit_code']==0 and j.get('stop_requested') and not j['panic'],n+' shutdown')
    a=j['command']
    check(a[a.index('-nic')+1]=='none' and a[a.index('-smp')+1]=='4' and '-nodefaults' in a,n+' isolated')
    check(not set(a).intersection(['-drive','-nicdev','-netdev','-virtfs','-fsdev','-hda','-blockdev']),n+' disk')
    check(all(x.startswith('loader,')for i,x in enumerate(a) if i and a[i-1]=='-device'),n+' loaders')
    check('root=/dev/ram0 ' in a[a.index('-append')+1],n+' RAM')
    for k in ('kernel','av_camera','ramfs'):check(j[k]==inputs[k],n+' '+k)
    dial=j['peer_profile'] in DIALS
    check(dial==('panel' not in inputs),n+' profile')
    binary='qemu-r5-dial' if dial else 'qemu-r5-panel' if n in DIAGNOSTIC else 'qemu-r5-desktop'
    if j['peer_profile'] in LINKS:binary='qemu-r5-vlink'
    if j['peer_profile']=='station':binary='qemu-r5-station'
    direct=j['peer_profile'] in BODY
    if direct:binary='qemu-r5-body'
    if j['peer_profile'] in ALL_FILES:binary='qemu-r5-controllers'
    if j['peer_profile'] in VENDOR_INIT:binary='qemu-r5-ports'
    from peer_profiles import ENDPOINT
    if j['peer_profile'] in ENDPOINT:binary='qemu-r5-link'
    check(j['emulator_sha256']==inputs['panel' if n in DIAGNOSTIC else 'desktop']
          and a[0].endswith('/'+binary),n+' board')
    b=findings(text)
    app_evidence='thread_sample'
    if j['peer_profile'] in ('station',)+BODY and not b['appfw_task']:
        # The serial console interleaves shell output with printk even
        # within individual words. Require an independent matching pair
        # with the task name, destination, sequence number and Linux TID.
        # This never substitutes for the executable mapping itself.
        for seq,tid in re.findall(r'R5_CP_CALLER dst=0x912503d0 seq=(\d+) tid=(\d+) comm=AppFw\b',text):
            if re.search(rf'R5_BUSINESS seq={seq} task={tid} service=0x912503d0 client=0x811d6\w+ op=0x4 size=8 answer=8 ready=[01] rc=0',text):
                b['appfw_task']=True
                app_evidence='caller_and_command4'
                break
    profile=j['peer_profile']
    expected=22
    if profile in ('usbdrivers',)+VENDOR_INIT:expected=25
    if profile in EXTRA_DRIVERS:expected=29 if profile=='ioinit' else 31 if profile=='slotinit' else 32
    check(b['cpus']==4 and b['modules_ok']==expected and not b['exception'] and
          all(b[key] for key in ('kernel','stock_user_space','bootin','im','graphics','appfw_task',
              'appfw_mapping','bt_property_socket')),n+' app')
    check(not any(s in text for s in ('Internal error: Oops','Entering exception monitor',
             'im.elf: lib_assert.cpp','assert at cons/')),n+' guest error')
    m=panel_proof.inspect(d,text,b)
    if j['peer_profile'] in ('station',)+BODY:m['appfw_evidence']=app_evidence
    proof=m['display_proof']
    check(proof['keys_matched'] and proof['pe_syncs'] and proof['language_frame']==1,n+' keys')
    short=STARTS+DIAL_STARTS+RESET[:1]+DIAL_RESET[:1]+full.STARTS+full.RESET[:1]
    if n=='resolution':
        # Preloaded inputs can advance through the home tile before scanout.
        # Keep the home field untouched. Independently require the reviewed
        # first shooting page and the later return to that exact page.
        imager_proof.fast_path(d,text)
    elif n not in short and not boot_only:
        check(m['menu_frame_verified'],n+' home')
        if n not in ('powerpage','tour'):check(m['menu_interaction_verified'],n+' photography')
    if direct:
        check('R5_ADC_REGISTER' not in text and 'R5_ADC_SAMPLE' not in text and
              'liro_adc) error' not in text and j['stock_adc'],n+' stock ADC')
        gpe=lines(d/'gpe.log')
        for unit in (0,1):
            check(f'ADC_START unit={unit} n=1024 ports=0fff' in gpe,n+' ADC')
        m['sample_units']=[0,1]
    elif dial:
        check('R5_ADC_REGISTER id=720018 rc=0' in text and 'liro_adc) error' not in text,n+' ADC')
        for unit in (0,1):
            # Busy UARTs can contribute one newline inside a printk.
            # Retain every byte of the expected key and value.
            target=f'R5_ADC_SAMPLE source=410025 unit={unit} size=40'
            check(target in text or any(target[:i]+'\n'+target[i:] in text
                  for i in range(1,len(target))),n+' ADC channels')
        m['sample_units']=[0,1]
    if n in DIAGNOSTIC or n in (DIAL_TRACE,TRIAL) or n in imager_proof.CASES or n in full.LANGS:
        vals=re.findall(r' K id=(\w+) val=(\w+)',lines(d/'loop.log'))
        codes=[(int(k,16),int(v,16)) for k,v in vals]
        init=len(camera.CODES)
        check(len(codes)>=init and set(codes[:init])=={(c,0)for c in camera.CODES.values()},n+' GPIO init')
        seq=(d/'keys.in').read_text('ascii')
        expected=[(0x71c9,1),(0x71ca,1)] if dial else []
        pairs=0
        for c in seq:
            if c in 'ivq':expected.append((0x71c9,'ivq'.index(c)+1))
            elif c in '12345':expected.append((0x71ca,int(c)))
            else:
                pairs+=1
                expected.extend([(camera.CODES[c],1),(camera.CODES[c],0)])
        check(codes[init:]==expected and len(seq)==proof['pressed'],n+' GPIO trace')
        m.update(input_driver_pairs=pairs,dial_changes=len(seq)-pairs,keys=seq,driver_log=digest(d/'loop.log'))
        check(proof['archive_ok'],n+' frame archive')
    counters=re.findall(r'R5_CP_COUNT final accepted=(\d+) released=(\d+) retained=0 inflight=0 rejected=0 faulted=0',text)
    if counters:
        total,released=counters[-1]
        check(total==released,n+' message pool')
        m['cp_sample_accepted_and_released']=int(total)
    return dict(source=d.relative_to(D).as_posix(),serial=j['log_sha256'],seconds=j['seconds'],modules=b['modules_ok'],
                cpus=b['cpus'],bootin=b['bootin'],im=b['im'],appfw=b['appfw_task'],**m)

def export(raw,filename,publish):
    sha=panel_proof.signature(raw)
    if publish:
        dest=OUTPUT/(filename+'.png')
        dest.parent.mkdir(parents=True,exist_ok=True)
        pixels=camera.rgba(raw)
        Image.frombytes('RGBA',(640,480),pixels).save(dest)
        with Image.open(dest) as im:check(im.tobytes()==pixels,str(dest))
    return sha

def captures(publish):
    refs={}
    for name,selected in KEYS.items():
        for seq,label in selected.items():
            p=pageid.origin(name,seq)
            h=export(p.read_bytes(),label,publish)
            if label in PIN:check(PIN[label]==h,label)
            refs[label]=dict(source=p.relative_to(D).as_posix(),sha256=h)
    for before,changed,back in (('ratio-32','ratio-169','ratio-back'),('video-60','video-120','video-back'),
                                 ('sq-60','sq-30','sq-back'),('my-menu','my-sq','my-menu-back')):
        def raw(id):return (D/refs[id]['source']).read_bytes()
        check(raw(before)==raw(back) and raw(before)!=raw(changed),changed)
    check(raw('sq-30')==raw('sq-checked') and raw('sq-exit')==raw('standby'),'S&Q reopen')
    return refs

def trial_file(seq):
    f,=(path(TRIAL)/'readbacks').glob(f'{seq:03}_*.raw')
    return f

def practice(publish):
    d=path(TRIAL)
    expected='dddddeexdeemldrddedddemv5imedemrdddderm2ruuuuerm1muu'
    check((d/'keys.in').read_text('ascii')==expected,'practice inputs')
    scan={}
    pressed=0
    for line in lines(d/'gpe.log').splitlines():
        if line.startswith('KEY_DOWN '):pressed+=1
        if m:=panel_proof.FRAME.match(line):
            scan.setdefault((pressed,m[3]),int(m[1]))
    pins={5:'204d94c5206173d7',12:'89dc03c82b587cb5',15:'ef4df7f71654a97b',18:'17d57009567df0ed',
          22:'f605e0f9e6a3eed9',23:'82b66a5ae0934bca',24:'943e0b49d3d10572',25:'d19403ef29bd1c33',
          26:'e373168120fa11fd',27:'aaed3c8bf4fd5c46',28:'ff99bb475b857c61',30:'a8785e8478c71361',
          32:'d4e8852aaa7536ff',36:'2787f355d8a0bfe6',37:'4d84ad4a6581ee24',38:'2787f355d8a0bfe6',
          40:'46ae9c71fa1f7458',41:'2787f355d8a0bfe6',47:'d4e8852aaa7536ff',52:'ef4df7f71654a97b'}
    frames={}
    for n,pin in pins.items():
        p=trial_file(n)
        raw=p.read_bytes()
        sha=export(raw,f'practice/{n:02}',publish)
        check(sha.startswith(pin) and (n,sha) in scan,'setting readback '+str(n))
        frames[n]=dict(source=p.relative_to(D).as_posix(),sha256=sha,scanout=scan[(n,sha)])
    def raw(n):return trial_file(n).read_bytes()
    check(raw(52)==raw(15) and raw(22)!=raw(27)!=raw(30),'aspect ratio restoration')
    check(raw(32)==raw(47)!=raw(36)==raw(38)==raw(41),'ISO 100 in M and P, restore AUTO')
    return dict(session=TRIAL,keys=expected,frames=frames)

def pages(publish,session=PAGES,*,locale=None):
    directory=path(session)
    cn=session in (CN_PAGES,full.CN) if locale is None else locale=='cn'
    folder=('full-' if session in (full.CN,full.ZH) else '')+('cn' if cn else 'pages')
    if locale is not None:folder='system-'+locale
    lang='cn' if cn else 'zh'
    stats=read(directory/'pages/progress.json')
    items=[e for e in stats if e['event'].startswith('page ')]
    check([int(e['event'].split()[1])for e in items]==list(range(2,58))+[1],'page sequence')
    expected=''.join(e['event'][-1]for e in stats if e['event'].startswith(('guide ','key ')))
    check(expected==(directory/'keys.in').read_text('ascii') and len(expected)==(200 if cn else 199)
          and expected.startswith(camera.GUIDES[lang][0]),'page keys')
    markers=[]
    pressed=0
    for s in lines(directory/'gpe.log').splitlines():
        if s.startswith('KEY_DOWN '):pressed+=1
        if m:=panel_proof.FRAME.match(s):markers.append((int(m[1]),m[3],pressed))
    data=[]
    captions=lines(D/('catalog-cn.txt' if cn else 'catalog.txt')).splitlines()
    check(len(captions)==57,'caption count')
    for row in items:
        n=int(row['event'][5:])
        file=directory/'pages'/f'{n:02}.raw'
        raw=file.read_bytes()
        check(pageid.classify(raw)==(n,0),'page '+str(n))
        sha=export(raw,folder+f'/{n:02}',publish)
        check(sha.startswith(row['frame']),'capture digest')
        ids=[i for i,h,k in markers if h==sha and k==row['keyups']]
        check(ids and row['screen']=='scr7001_1003','detail screen '+str(n))
        number,group,title,terms=captions[n-1].split('|')
        check(int(number)==n,'index order')
        data.append(dict(page=n,group=group,title=title,terms=terms,sha256=sha,scanout=ids[0],
                         keys=row['keyups'],seconds=row['sec'],source=file.relative_to(D).as_posix()))
    check(len({v['sha256'] for v in data})==57,'unique frames')
    return sorted(data,key=lambda v:v['page'])

def rotary(publish,session=ROTARY):
    """Check both the virtual contacts and the camera-rendered mode badge."""
    d=path(session)
    directory=d/'detents'
    seq=(d/'keys.in').read_text('ascii')
    check(seq=='ddddeexdeemm2435vmm3421qmm2435i1mldr','dial sequence')
    badges={
        'i1':'c8648a79f2f8c10f','i2':'e2eaacf9db470639','i4':'8944892ea91c1414',
        'i3':'f1a64f6f460cae96','i5':'c516e1253896d869',
        'v1':'8047a834f7096c75','v2':'fc9446622bfe633e','v4':'b258ab522293dc14',
        'v3':'b5be676e50e6b65a','v5':'d688ecd2f92dec83',
        'q1':'5f9cef11c00b592c','q2':'f68c9cca7a5d092e','q4':'05aa05b2d799d254',
        'q3':'eab2d81eb97a21a5','q5':'9730376f1b9f578c'}
    extra={'home-v':'b2089f6e06e5bc60','home-q':'d34cb0a1efd77661',
           'photo-menu':PIN['shooting'],'auto-again':'6bcf74abbc15eaec'}
    system=read(d/'guest.json')['peer_profile'] in ('station',)+BODY
    if session==full.ROTARY or system:
        extra.update(full.DIAL_FRAMES)
    log=lines(d/'gpe.log')
    changes=re.findall(r'^DIAL_SET key=(.) level=([0-9a-f]{8})$',log,re.M)
    expected=[]
    positions=['i1']
    low,high='i','1'
    for ch in seq:
        if ch in 'ivq':low=ch
        if ch in '12345':high=ch
        if ch in camera.ROTARY:
            level=(1<<(10+'qiv'.index(low))) | (1<<(13+'34215'.index(high)))
            expected.append((ch,f'{level:08x}'))
        positions.append(low+high)
    check(changes==expected,'ADC contacts')
    markers={}
    pressed=0
    for s in log.splitlines():
        if s.startswith('KEY_DOWN '):pressed+=1
        if m:=panel_proof.FRAME.match(s):markers.setdefault((pressed,m[3]),int(m[1]))
    records={}
    for row in read(directory/'progress.json'):
        label=row['label']
        n=row['presses']
        check(label in (badges|extra) and label not in records and positions[n]==row['position'],label)
        file=directory/(label+'.raw')
        raw=file.read_bytes()
        sha=export(raw,('system-dials/' if system else 'full-dials/' if session==full.ROTARY else 'dials/')+label,publish)
        check(sha==row['sha256'] and sha.startswith(row['code']) and (n,sha) in markers,label+' readback')
        region=b''.join(raw[y*1280:y*1280+190] for y in range(36,121))
        badge=hashlib.sha256(region).hexdigest()
        check(badge==row['marker'],label+' badge')
        if label in badges:
            check(label==row['position'] and badge.startswith(badges[label]),label+' icon')
        elif label=='auto-again' and system:
            # The blinking no-card banner at the top-left is the only
            # difference. Require one of the two full-frame originals,
            # observed within this boot as well as in the fixed controls.
            initial=(directory/'i1.raw').read_bytes()
            check(sha[:16] in camera.STANDBY[2:] and sha in [h for k,h in markers if k==12] and
                  raw[26*1280:]==initial[26*1280:],label+' no-card blink')
        else:
            check(sha.startswith(extra[label]),label+' screen')
        records[label]=dict(position=row['position'],keys=n,scanout=markers[(n,sha)],sha256=sha,
                            source=file.relative_to(D).as_posix(),badge=badge,seconds=row['seconds'])
    check(set(records)==set(badges)|set(extra) and records['i1']['badge']==records['auto-again']['badge'],
          'mode coverage')
    shots={}
    for name in ['i','v','q','photo']:
        file=directory/('window-'+name+'.png')
        shots[name]=digest(file)
        if publish:
            png='windows-dial.png' if name=='photo' else 'windows-'+name+'.png'
            if session==full.ROTARY:png='full-'+png
            if system:png='system-'+png
            (OUTPUT/png).write_bytes(file.read_bytes())
    return dict(session=session,changes=len(changes),positions=list(badges),screens=records,windows=shots)

def business():
    d=path('powerpage')
    text=lines(d/'guest.log')
    q=lines(d/'queues.log')
    ops=re.findall(r'R5_BUSINESS seq=(\d+) task=(\d+) service=0x912503d0 client=(0x[0-9a-f]+) op=0x(\w+) size=(\d+) answer=(\d+) ready=1 rc=0',text)
    check({(op,size,reply)for _,_,_,op,size,reply in ops}>={('4','8','8'),('0','20','20'),('1','12','12')},'business')
    complete=re.findall(r'ev=end \S+ rc=(-?\d+)',q)
    check('# complete=1' in q and len(complete)>=2 and set(complete)=={'0'},'status')
    for tag in ('send pc=\\w+ q=0x912503d0','received pc=\\w+ rc=0','command_match','status_ok','close_result pc=\\w+ rc=0'):
        check(len(re.findall('ev='+tag,q))==len(complete),tag)
    return dict(experiment='powerpage',completed_calls=len(complete),queue_log=digest(d/'queues.log'),
                observed=[dict(seq=int(seq),tid=int(tid),client=client,command=int(cmd,16),request_bytes=int(size),
                               reply_bytes=int(reply))for seq,tid,client,cmd,size,reply in ops])

def desktop(publish):
    start=[]
    for name in STARTS+DIAL_STARTS:
        d=path(name)
        x=read(d/'startup.json')
        check(x['ok'] and x['session']==name and x['u']==panel_proof.LANGUAGE and x['d']!=x['u'],'cold boot')
        check((d/'keys.in').read_bytes()==b'du',name)
        seen=[m[3]for l in lines(d/'gpe.log').splitlines() if (m:=panel_proof.FRAME.match(l))]
        check(seen[1]==x['u'] and x['d'] in seen[2:] and seen[-1]==x['u'],name)
        start.append(dict(session=name,profile='dial' if name in DIAL_STARTS else 'screen',language_s=x['language_s']))
    windows=[]
    for name,lang in [(ZH,'zh'),(EN,'en')]+DIAL_VIEW:
        d=path(name)
        samples={e['phase']:e for e in read(d/'qt-test.json')}
        ref=samples['shooting']['code']
        check(ref==samples['paused']['code']==samples['back']['code']!=samples['changed']['code'],lang)
        check((d/'keys.in').read_text()==camera.GUIDES[lang][0]+'ldrdu',lang+' keys')
        png,=(d/'captures').glob('*.png')
        photo={'cn':trial_file(15),'zh':pageid.origin('zh',22),'en':pageid.origin('ratio',18)}[lang]
        with Image.open(png) as im:
            check(im.size==(640,480) and im.mode=='RGBA' and im.tobytes()==camera.rgba(photo.read_bytes()),'F12')
        file=d/'window-shooting.png'
        if publish:
            prefix='desktop' if name in (ZH,EN) else 'desktop-dial'
            (OUTPUT/f'{prefix}-{lang}.png').write_bytes(file.read_bytes())
            if lang=='cn':
                for key in ('loading','choose','menu','compact'):
                    (OUTPUT/f'windows-{key}.png').write_bytes((d/f'window-{key}.png').read_bytes())
        windows.append(dict(session=name,lang=lang,screen=digest(file),shot=digest(png),
                            home_seconds=samples['menu']['elapsed'],language_seconds=samples['language']['elapsed']))
    info=dict(cold_starts=start,windows=windows,standby_session=IDLE,idle_seconds=idle_check(IDLE),
              restart=restart_check(RESET,'windows.png',publish))
    if DIAL_IDLE:
        info.update(dial_standby_session=DIAL_IDLE[0],dial_idle_seconds=idle_check(DIAL_IDLE[0]))
    if DIAL_RESET:
        info['dial_restart']=restart_check(DIAL_RESET,'windows-restart.png',publish)
    return info

def idle_check(name):
    steps={v['event']:v for v in read(path(name)/'desktop.json')}
    idle=round(steps['key d']['elapsed']-steps['shooting']['elapsed'],2)
    check(steps['automatic pause']['paused'] and idle>65 and steps['key d']['paused'] and
          not steps['resume with down']['paused'] and steps['resume with down']['frame']!=
          steps['shooting']['frame']==steps['back to first row']['frame'],'power management')
    return idle

def restart_check(names,output,publish):
    previous,following=map(path,names)
    reset=read(following/'restart.json')
    check(reset['platform']=='windows' and reset['first']==previous.name and reset['second']==following.name
          and (previous/'keys.in').read_bytes()==b'd' and (following/'keys.in').read_bytes()==b'ddddeexdeemldr'
          and 'paused' in lines(previous/'power.tsv') and 'paused' not in lines(following/'power.tsv'),
          'restart')
    reset['screenshot_sha256']=digest(following/'native-qt.png')
    shot,=(following/'captures').glob('*.png')
    with Image.open(shot) as im:
        orig=path(full.ZH)/'pages/03.raw' if read(following/'guest.json')['peer_profile'] in ('full','station')+BODY else pageid.origin('zh',22)
        check(im.size==(640,480) and im.mode=='RGBA' and im.tobytes()==camera.rgba(orig.read_bytes()),'Ctrl+S')
    reset['saved_frame_sha256']=digest(shot)
    if publish:(OUTPUT/output).write_bytes((following/'native-qt.png').read_bytes())
    return reset

def verify(publish=False):
    inputs=stock.audit()
    inputs['panel']=digest(D/'out/qemu-r5-panel')
    sessions={n:check_launch(n,inputs)for n in DIAGNOSTIC+STARTS+[PAGES,ZH,EN,IDLE]+RESET}
    dial=stock.audit('dial')
    check(inputs['programs']==dial['programs'],'vendor files changed')
    for name in [DIAL_TRACE,TRIAL,DIAL_PAGES,CN_PAGES,ROTARY]+DIAL_STARTS+DIAL_RESET+DIAL_IDLE+[x[0] for x in DIAL_VIEW]:
        sessions[name]=check_launch(name,dial)
    imager=imager_proof.compare(dial,sessions,check_launch,export,publish)
    count=sum(v.get('input_driver_pairs',0)for v in sessions.values())
    report=dict(inputs=inputs,dial_inputs=dial,imager=imager,wait_controls=wait_proof.verify(),business=business(),sessions=sessions,
                input_driver_pairs=count,captures=captures(publish),desktop=desktop(publish),
                all_pages_session=PAGES,pages=pages(publish),rotary=rotary(publish),practice=practice(publish))
    second=pages(False,DIAL_PAGES)
    same=[v['page']for v,w in zip(report['pages'],second)if v['sha256']==w['sha256']]
    check(same==list(range(1,58)),'page regression')
    report['dial_pages']=dict(session=DIAL_PAGES,identical_pages=same,frames=second)
    report['cn_pages']=pages(publish,CN_PAGES)
    report['cn_session']=CN_PAGES
    check(report['cn_pages'][2]['sha256']==digest(trial_file(15)),'cn trial page')
    report['full']=full.verify(publish,report,check_launch,export,pages,rotary,idle_check,restart_check)
    report['input_driver_pairs']=sum(v.get('input_driver_pairs',0)for v in sessions.values())
    if publish:
        (OUTPUT/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        import gallery
        gallery.build(report)
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--publish',action='store_true',help='export the PNGs and write proof/checks.json')
    args=parser.parse_args()
    r=verify(args.publish)
    print('Stock files',r['inputs']['stock_files'],'links',r['inputs']['stock_links'])
    print('PASS 0x912503D0',[(k['name'],k['receive_latency_us'])for k in r['wait_controls']])
    print('PASS 4.00 calls',r['business']['completed_calls'],'release pairs',r['input_driver_pairs'])
    print('PASS sessions',len(r['sessions']),'cold starts',len(r['desktop']['cold_starts'])+len(r['full']['starts']),
          'idle seconds',r['desktop']['idle_seconds'])
    print('PASS raw pages',len(r['pages']),'keys',r['sessions'][PAGES]['display_proof']['pressed'],
          'captures',len(r['captures']))
    print('PASS dial positions',len(r['rotary']['positions']),'identical pages',len(r['dial_pages']['identical_pages']))
    print('PASS zh-Hans',len(r['cn_pages']),'pages,',len(r['practice']['frames']),'setting readbacks')
    print('PASS field 0/1, JPEG and 8K',sum(len(x['frames']) for x in r['imager'].values()),'setting readbacks')
    print('PASS full',len(r['full']['cn']),'+',len(r['full']['zh']),'pages, 60M -> 26M -> 60M')
