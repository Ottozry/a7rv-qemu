"""Exercise the guest's original four wheel handlers in a disposable body.

Build device/build-rotary.sh in WSL first. This test uses no external camera
and never requests a body commit. Startup, screen hashes and AP dispatches
are recorded separately in the session folder.
"""
import json
import os
import time
from body_store import directory
from camera import BOOT,Camera,Guide


def run():
    instance='dialcheck'
    if (directory(instance)/'body.bin').exists():
        raise ValueError('requires the empty dialcheck test body')
    os.environ['R5_DIAL_TRACE']='1'
    os.environ['WSLENV']=':'.join(filter(None,(os.environ.get('WSLENV'),'R5_DIAL_TRACE/u')))
    vm=Camera('v5',instance=instance)
    vm.start()
    print(vm.name,flush=True)
    trace=vm.folder/'dial.log'
    report=[]

    def tick():
        vm.poll()
        if not vm.running or vm.fault or vm.shutting:
            raise RuntimeError((vm.name,vm.fault,vm.screen))
        time.sleep(.05)

    def wait(seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:tick()

    def note(label):
        pic=vm.save()
        report.append(dict(label=label,screen=vm.screen,hash=vm.code,image=pic.name,
                           received=trace.read_text('ascii').splitlines() if trace.exists() else []))
        (vm.folder/'rotary.json').write_text(json.dumps(report,indent=2)+'\n')
        print(label,vm.screen,vm.code,report[-1]['received'][-3:],flush=True)

    def turn(label,wheel,direction,count=1):
        for _ in range(count):
            if not vm.event(1,wheel,direction):raise RuntimeError('event')
        wait(1.3)
        note(f'{label}/{wheel}/{direction:+d}/{count}')

    def button(c):
        if not vm.key(c):raise RuntimeError(c)
        wait(1.8)
        note('button '+c)

    try:
        vm.guard(False)
        start=time.monotonic()
        while not vm.ready and time.monotonic()-start<120:tick()
        wait(1.3)
        if vm.code!=BOOT:raise RuntimeError(vm.code)
        g=Guide('cn')
        while not g.landed(vm.code,time.monotonic()):
            tick()
            c=g.advance(vm.code,time.monotonic())
            if c and not vm.key(c):raise RuntimeError(c)
        note('home')
        for i in range(4):
            turn('menu',i,1)
            turn('menu',i,-1)
        button('m')
        button('5')
        for i in range(4):
            turn('M',i,1)
            turn('M',i,-1)
        turn('burst',0,1,3)
        turn('burst',0,-1,3)
        if not vm.event(2,1):raise RuntimeError('S1')
        wait(.8)
        note('half')
        turn('held',1,1)
        turn('held',1,-1)
        if not vm.event(2,0):raise RuntimeError('release')
        wait(1.3)
        note('release')
        button('m')
    finally:
        vm.stop()
        vm.proc.wait(30)
    from rotary_proof import verify
    verify(vm.folder)


if __name__=='__main__':run()
