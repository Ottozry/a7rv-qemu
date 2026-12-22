"""Exercise the regular physical menu controls in a clean VM.
Capture the detail level of each observed menu page, not just its tab.
No setting is chosen past setup. All inputs in the scan are arrows.
"""
import sys,time,hashlib,json
from camera import Camera,Guide,HOME_CODES,test_profile
from pageid import classify,SPLIT,GROUPS
from pathlib import Path
def check(condition,why):
    if not condition:raise RuntimeError(why)

def visit():
    a=Camera(test_profile(sys.argv))
    out=a.folder/'pages'
    lang='cn' if '--cn' in sys.argv else 'zh'
    g=Guide(lang)
    print('session',a.name,flush=True)
    log=[]
    def record(tag):
        log.append(dict(event=tag,screen=a.screen,keyups=a.pressed,frame=a.code,
                        sec=round(time.monotonic()-a.started,3)))
        (out/'progress.json').write_text(json.dumps(log,indent=1)+'\n')
    def poll():
        a.poll()
        check(a.running and not a.shutting and not a.fault,'stopped '+a.fault)
        time.sleep(.05)
    def wait_for(f,sec):
        start=time.monotonic()
        while time.monotonic()-start<sec:
            poll()
            if f():return True
        return False
    def stroke(k,post=.82,target=None):
        check(k in 'ldr','read-only scan')
        # The no-card indicator blinks in the background. A new texture
        # or a released key alone does not establish a change of focus.
        poll()
        n=a.pressed
        before=a.code
        level={'l':'scr7001_1002','r':'scr7001_1003'}.get(k,a.screen)
        start=time.monotonic()
        check(a.key(k),'key '+k)
        def arrived():
            now=time.monotonic()
            if a.pressed!=n+1 or a.code==before or now-start<post or now-a.last_scanout<.19:return False
            if a.screen!=level or a.last_scanout<start:return False
            if k=='l' and a.code in HOME_CODES[lang]:return False
            if target is not None and page()!=target:return False
            return True
        check(wait_for(arrived,7),('key not consumed',k,a.pressed,a.screen,level,a.code,target))
        record('key '+k)
    def page():
        return classify(a.frame)[0]
    def capture(n):
        check(wait_for(lambda:page()==n and a.screen=='scr7001_1003',3),('page mismatch',n,page(),a.screen,a.code))
        time.sleep(.15)
        poll()
        check(page()==n,'transient frame')
        p=out/f'{n:02}.raw'
        with p.open('xb') as f:f.write(a.frame)
        record('page '+str(n))
        print('page',n,a.code,a.screen,a.pressed,flush=True)
    try:
        a.start()
        out.mkdir()
        check(wait_for(lambda:a.ready,120),'startup')
        record('language')
        while not g.finished:
            def step():
                key=g.advance(a.code,time.monotonic())
                if not key:return False
                check(a.key(key),'key rejected')
                record('guide '+key)
                return True
            check(wait_for(step,14),'guide')
        check(wait_for(lambda:a.pressed>=len(g.steps) and page()==2,8),'home')
        time.sleep(2.25)
        capture(2)
        for target in GROUPS[2:]+[1]:
            stroke('l')
            stroke('d',target=target)
            stroke('r',.92,target)
            capture(target)
            if target+1 in SPLIT:
                for i in range(7):
                    stroke('d')
                    if page()==target+1:break
                capture(target+1)
        check(len(list(out.glob('*.raw')))==57,'set')
        print('PASS all 57 page markers and detail captures',flush=True)
    finally:
        a.stop()
        if a.proc:a.proc.wait(timeout=30)
if __name__=='__main__':visit()
