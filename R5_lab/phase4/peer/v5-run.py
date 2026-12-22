"""One isolated guest session. Scripted acceptance and optional manual controls."""
import sys,time,json
from camera import Camera,Guide,BOOT,CLEAR
args=sys.argv[1:]
instance=args.pop(0)
if instance=='main':raise ValueError('use isolated camera')
vm=Camera('v5',instance=instance)
vm.start()
print(vm.name,flush=True)
t0=time.monotonic()
def tick():
    vm.poll()
    if vm.fault or not vm.running:raise RuntimeError((vm.fault,vm.name))
    time.sleep(.055)
def wait(t):
    end=time.monotonic()+t
    while time.monotonic()<end:tick()
def note(item):
    print(round(time.monotonic()-t0,1),item,vm.code,vm.screen,flush=True)
    if vm.frame and vm.code!=CLEAR:vm.save()
try:
    vm.guard(False)
    while not vm.ready and time.monotonic()-t0<100:tick()
    wait(1.3)
    note('first')
    for cmd in args:
        if cmd=='guide':
            if vm.code!=BOOT:raise ValueError(vm.code)
            g=Guide('cn',complete=True)
            while not g.landed(vm.code,time.monotonic()):
                tick()
                ch=g.advance(vm.code,time.monotonic())
                if ch and not vm.key(ch):raise ValueError(ch)
        elif cmd=='off':
            (vm.folder/'off').touch()
            vm.event(4)
            wait(2.5)
            vm.event(5,int(vm.setup_done))
            end=time.monotonic()+36
            while time.monotonic()<end and not (vm.folder/'committed').exists():
                if (vm.folder/'save-failed').exists():raise ValueError('save failed')
                tick()
            if not (vm.folder/'committed').exists():raise TimeoutError('no commit')
        elif cmd.startswith('w:'):wait(float(cmd[2:]))
        elif cmd.startswith('ev:'):
            vm.event(*map(int,cmd[3:].split(',')))
            wait(1.2)
        elif cmd=='live':
            while not (vm.folder/'finish').exists() and time.monotonic()-t0<480:
                if (vm.folder/'snap').exists():
                    (vm.folder/'snap').unlink()
                    note('manual')
                tick()
        else:
            for ch in cmd:
                if not vm.key(ch):raise ValueError(ch)
                wait(1.2)
        note(cmd)
finally:
    vm.stop()
    vm.proc.wait(22)
