"""Scripted native AP diagnostics. This script only uses uniquely named disposable bodies."""
from camera import Camera, Guide, BOOT, CLEAR
from v6.firmware import choose
from body_store import directory,commit,decode
from pathlib import Path
import json,struct,sys,secrets,os,time
args=sys.argv[1:]
tag='q6_'
if args and args[0]=='--v8':
    args.pop(0)
    from v8.firmware import choose
    tag='q8_'
if args and args[0]=='--v7':
    args.pop(0)
    from v7.firmware import choose
    tag='q7_'
fw=choose(args.pop(0))
inst=tag+fw.sha[:8]+'_'+secrets.token_hex(4)
reload_body=args and args[0].startswith('again:')
if reload_body:
    inst=args.pop(0)[6:]
    fw.check_body(inst)
    assert inst.startswith(tag)
root=directory(inst)
if not reload_body:root.mkdir()
else:assert (root/'body.bin').is_file()
if args and args[0].startswith('seed'):
    key=args.pop(0)
    source='qa_414532e4' if key=='seed' else key.split(':',1)[1]
    assert source=='qa_414532e4' or source.startswith(tag+fw.sha[:8]+'_')
    commit(root/'body.bin',decode((directory(source)/'body.bin').read_bytes()))
a=Camera('v5',firmware=fw,instance=inst)
print(a.name,inst,flush=True)
results=[]
t0=time.monotonic()
def tick():
    a.poll()
    if not a.running or a.fault:
        raise RuntimeError((a.name,a.screen,a.fault,(a.folder/'launcher.log').read_text('utf8',errors='ignore')[-700:]))
    time.sleep(.035)
def delay(t):
    end=time.monotonic()+t
    while time.monotonic()<end:tick()
def shot(label):
    if tag=='q8_' and a.code==CLEAR:
        print('transition',label,a.screen,flush=True)
        return
    if a.frame:
        item=dict(label=label,seconds=round(time.monotonic()-t0,2),frame=a.code,screen=a.screen,capture=a.save().name)
        f=a.preview.latest
        item.update(fps=round(a.preview.fps,1),frames=a.preview.frames,bad=a.preview.bad,
                    error=a.preview.error,params=a.preview.flags)
        if f and time.monotonic()-f.at<1:
            from PIL import Image
            (a.folder/'lcd').mkdir(exist_ok=True)
            item.update(lcd=f'{len(results):02}.png',words=f.words)
            Image.frombytes('RGB',(640,480),f.rgb).save(a.folder/'lcd'/item['lcd'])
        print(label,a.screen,a.code,item['fps'],f and f.exposure,item['error'],flush=True)
        results.append(item)
        (a.folder/'steps.json').write_text(json.dumps(results,indent=2))
def run(k):
    if k=='scene' and tag=='q8_':
        from v6.source import Source
        src=Source(a.preview)
        src.epoch=a.preview.flags[1]
        src.select(1,Path(__file__).resolve().parent/'out/scene8.png')
        until=time.monotonic()+18
        while time.monotonic()<until and not src.error:
            tick()
            if a.preview.latest and a.preview.latest.epoch==src.epoch and a.preview.latest.kind==1:break
        else:raise RuntimeError(src.error or 'no scene received')
        delay(1)
    elif k=='guide':
        a.guiding=True
        g=Guide('cn',True)
        while not g.landed(a.code,time.monotonic()):
            tick()
            ch=g.advance(a.code,time.monotonic())
            if ch:assert a.key(ch)
        a.guiding=False
    elif k.startswith('w:'):delay(float(k[2:]))
    elif k.startswith('iso:'):
        a.preview.configure(iso=int(k[4:]))
        delay(1.2)
    elif k.startswith('r:'):
        wheel,count=map(int,k[2:].split(','))
        for _ in range(abs(count)):
            assert a.event(1,wheel,1 if count>0 else -1)
            delay(.32)
        delay(1.05)
    elif k.startswith('s:'):
        assert a.event(2,int(k[2:]))
        delay(1.2)
    elif k.startswith('t:'):
        x,y=map(int,k[2:].split(','))
        assert a.event(3,1,x,y)
        delay(.15)
        assert a.event(3,0,x,y)
        delay(1.3)
    elif k=='live':
        path=a.folder/'orders'
        path.touch()
        with path.open('r') as f:
            while time.monotonic()-t0<640:
                line=f.readline().strip()
                if line=='end':return
                elif line:
                    for v in line.split():run(v)
                tick()
    elif k!='snap':
        for ch in k:
            if tag=='q8_':
                until=time.monotonic()+8
                while not a.ready and time.monotonic()<until:tick()
            assert a.key(ch)
            delay(1.5)
    shot(k)
try:
    if tag=='q8_' and args and args[0]=='nocard':
        args.pop(0)
        a.no_card=True
    if tag=='q7_' and args and args[0]=='control':
        args.pop(0)
        a.cp_off_control=True
    a.start()
    a.guard(False)
    while not a.ready and time.monotonic()-t0<130:
        tick()
        if tag=='q8_' and a.screen=='scr0132_0001' and time.monotonic()-t0>58:
            raise RuntimeError('no first LCD at '+a.name)
    if not a.ready:raise RuntimeError('startup timeout '+a.name)
    delay(2)
    shot('first')
    for k in args:run(k)
    a.power_off()
    while a.running and time.monotonic()-t0<770:a.poll();time.sleep(.05)
    assert a.committed and not a.save_error
    print('PASS',a.name,flush=True)
finally:
    if a.running:a.stop();a.proc.wait(30)
