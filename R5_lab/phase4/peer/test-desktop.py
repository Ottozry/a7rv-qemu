"""Integration smoke test for the Windows/WSL control path, no physical camera."""
from camera import Camera, Guide, CODES, time, HERE, HOME_CODES, photo_target, test_profile
import sys,json
from pathlib import Path
from pageid import classify

def require(condition,message):
    if not condition:raise RuntimeError(message)
def test(lang,standby):
    a=Camera(test_profile(sys.argv))
    guide=Guide(lang)
    marks=[]
    def event(kind):
        row=dict(event=kind,elapsed=round(time.monotonic()-a.started,2),frame=a.code,
                 page=a.screen,presses=a.pressed,paused=a.paused)
        marks.append(row)
        print(json.dumps(row),flush=True)
    def wait_for(f,timeout):
        t=time.monotonic()
        while time.monotonic()-t<timeout:
            a.poll()
            if a.fault:raise RuntimeError(a.fault)
            if f():return
            time.sleep(.047)
        raise TimeoutError((a.code,a.screen,a.status,a.pressed,a.received))
    def key(k):
        require(a.key(k),f'key {k}')
        event('key '+k)
    print(a.folder,flush=True)
    try:
        a.start()
        wait_for(lambda:a.ready,100)
        event('boot')
        while not guide.finished:
            def advance():
                k=guide.advance(a.code,time.monotonic())
                if not k:return False
                key(k)
                return True
            wait_for(advance,13)
        wait_for(lambda:'scr7001_1003' in a.screen and a.code in HOME_CODES[lang],14)
        event('menu')
        wait_for(lambda:a.pressed==len(guide.steps),4)
        a.pause()
        wait_for(lambda:a.paused,4)
        event('manual pause')
        time.sleep(1.2)
        a.resume()
        wait_for(lambda:not a.paused,4)
        event('manual resume')
        target=photo_target(a.profile,lang)
        for k in 'ldr':
            total=a.pressed
            previous=a.code
            key(k)
            def focused():
                if a.pressed!=total+1 or a.code==previous:return False
                if k=='r':return a.screen=='scr7001_1003' and a.code==target
                if a.screen!='scr7001_1002' or a.code in HOME_CODES[lang]:return False
                if k=='l':return True
                return a.code=='cac978aa0e1f08a0' if lang=='en' else classify(a.frame)[0]==3
            wait_for(focused,8)
            time.sleep(.62)
        wait_for(lambda:a.code==target,5)
        event('shooting')
        a.save()
        if standby:
            wait_for(lambda:a.paused,46)
            event('automatic pause')
            # Keep the controller and the private session alive for over
            # a minute wall time without generating any UI events.
            start=time.monotonic()
            wait_for(lambda:time.monotonic()-start>32,38)
            require(a.code==target and not a.shutting,'screen lost')
            total=a.pressed
            key('d')
            wait_for(lambda:not a.paused and a.pressed>total and a.code!=target,6)
            event('resume with down')
            key('u')
            wait_for(lambda:a.code==target and a.pressed==total+2,6)
            event('back to first row')
        require(a.cpus==4 and a.swap and not a.shutting,'guest ready')
    finally:
        a.stop()
        if a.proc:
            rc=a.proc.wait(timeout=30)
            event(f'exit {rc}')
            (a.folder/'desktop.json').write_text(json.dumps(marks,indent=2)+'\n')
    j=json.loads((a.folder/'guest.json').read_bytes())
    require(not rc and not j['observations']['exception'] and j['stop_requested'],'exit')
    require(j['stream'] and not list(a.frames.glob('*.raw')),'bounded output')
    require(j['command'][j['command'].index('-nic')+1]=='none','offline')
    print('PASS',a.name,lang)
if __name__=='__main__':
    test(sys.argv[1] if len(sys.argv)>1 else 'zh','--idle' in sys.argv)
