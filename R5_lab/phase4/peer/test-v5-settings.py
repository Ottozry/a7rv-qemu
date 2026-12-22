"""Change Av/Tv rotation and video system via the native menu in a new body."""
from camera import Camera,Guide,HOME_CODES
from body_store import directory,decode
from pageid import classify
import time,secrets,json,hashlib
name='prefs_'+secrets.token_hex(4)
report={'instance':name,'pass':False,'steps':[]}
def until(check,t=12):
    stop=time.monotonic()+t
    while time.monotonic()<stop:
        a.poll()
        if a.fault or a.save_error:raise RuntimeError((a.name,a.fault,a.save_error))
        if check():return
        time.sleep(.05)
    raise TimeoutError((a.name,a.screen,a.code))
def delay(t=1.35):
    now=time.monotonic()
    until(lambda:time.monotonic()>now+t,t+3)
def shot(label):
    item=dict(session=a.name,label=label,screen=a.screen,frame=a.code,png=a.save().name)
    print(item,flush=True)
    report['steps'].append(item)
    write()
def write():
    (directory(name)/'preferences.json').write_text(json.dumps(report,indent=2)+'\n')
def tap(x,y):
    assert a.event(3,1,x,y)
    delay(.14)
    assert a.event(3,0,x,y)
    delay(1.45)
def page(num):
    until(lambda:classify(a.frame)[0]==num)
def key(k):
    assert a.key(k)
    delay()
def off():
    a.power_off()
    until(lambda:not a.running,110)
    assert a.committed and a.proc.returncode==0
    log=(a.folder/'guest.log').read_text('utf8',errors='replace')
    assert '-> scr0039_shutdown' in log and 'R5_BODY_SYNC rc=0' in log
    return hashlib.sha256(decode((directory(name)/'body.bin').read_bytes())).hexdigest()
for cycle in range(3):
    a=Camera('v5',instance=name)
    a.start()
    a.guard(False)
    print(name,a.name,flush=True)
    try:
        until(lambda:a.ready,110)
        delay(1.3)
        if cycle==0:
            guide=Guide('cn',True)
            start=time.monotonic()
            while not guide.landed(a.code,time.monotonic()):
                assert time.monotonic()-start<60
                delay(.1)
                k=guide.advance(a.code,time.monotonic())
                if k:assert a.key(k)
            page(2)
            tap(24,403)
            page(43)
            tap(182,227)
            page(47)
            until(lambda:a.code=='ec4ce458cc44598f')
            shot('rotation-default')
            tap(257,232)
            until(lambda:a.code=='03abdb34f527a8a8')
            tap(170,169)
            until(lambda:a.code=='146e398e31030cf7')
            shot('rotation-reversed')
            digest=off()
        elif cycle==1:
            assert a.pressed==0 and a.screen=='scr0132_0001'
            assert 'loaded '+digest in (a.folder/'power.tsv').read_text()
            key('m')
            until(lambda:a.code=='146e398e31030cf7')
            shot('reversed-cold')
            tap(24,403)
            until(lambda:a.screen=='scr7001_1002')
            tap(183,69)
            page(43)
            tap(320,175)
            until(lambda:a.screen=='scr0203_0006' and a.code=='19ddb0f746b5a848')
            shot('ntsc-before')
            tap(324,299)
            until(lambda:a.code=='1c1e8dcf2e86f3d3')
            # The video system can spend tens of seconds completing its
            # internal transition before UPM accepts a normal OFF request.
            delay(9)
            if not a.shutting:key('e')
            delay(31)
            digest=off()
        else:
            assert a.pressed==0 and a.screen=='scr0132_0001'
            assert 'loaded '+digest in (a.folder/'power.tsv').read_text()
            key('m')
            page(43)
            shot('regional-menu')
            key('e')
            until(lambda:a.screen=='scr0203_0004' and a.code=='942f72519fbebbaa')
            shot('pal-after')
            key('e')
            key('l')
            until(lambda:a.screen=='scr7001_1002')
            tap(181,228)
            page(47)
            tap(257,232)
            until(lambda:a.screen=='scr7001_1005')
            shot('rotation-after')
            key('m')
            until(lambda:a.code=='146e398e31030cf7')
            shot('reversed-after')
            off()
    finally:
        if a.running:
            a.stop()
            a.proc.wait(24)
report['pass']=True
write()
print('PASS',name)
