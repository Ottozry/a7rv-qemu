"""Run a cold, isolated ILCE-7RM5 CP with read-only instrumentation.
No external job runner, AP service substitute, physical device, or network.
Short experiments use bounded dwell. A dwell alone never passes stage 1.
"""
import argparse, collections, hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
PEER=HERE.parent
sys.path.insert(0,str(PEER))
from v7.boot import IMAGE,SHA
CONFIG=IMAGE.with_name('tomco.txt')
from factory9 import PP,PP_SHA,factory,cp_layout
DMM=IMAGE.with_name('DmmCfg.bin')
DMM_SHA='25fddda0e5951f84bdf60627131d6f866723c2ecce85cb4b4de165924b06ccdf'
CONFIG_SHA='524bb8c841f29e609e7606d56e6d393023afa8e0d3f61acbce7f957572323115'
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
class Log:
    def __init__(self,q,folder):
        self.q=q
        self.counts=collections.Counter()
        self.irq=[0]*4
        self.tail=collections.deque(maxlen=16)
        self.tripped=threading.Event()
        self.tmp=folder
        self.reader=threading.Thread(target=self.run,daemon=True)
        self.reader.start()
    def run(self):
        with (self.tmp/'exceptions.log').open('w') as f:
            for s in self.q.stderr:
                line=s.rstrip()
                if line.startswith('Taking exception '):
                    key=line[17:]
                    if 'IRQ' in key and key[-1] in '0123':self.irq[int(key[-1])]+=1
                elif line.startswith('R5CP9 '):
                    f.write(line[:340]+'\n')
                    if 'EXPIRED' in line:self.tripped.set()
                    continue
                elif any(t in line for t in ('unassigned','Invalid read','Invalid write','DFAR','IFAR','unimplemented','Unhandled','error','unsupported','fault','rejected')):
                    key=line[:135]
                else:continue
                if len(self.counts)>4096 and key not in self.counts:key='other'
                self.counts[key]+=1
                if ('DFAR' in key or 'IFAR' in key or 'Abort]' in key) and self.counts[key]>=1:
                    self.tripped.set()
                if self.counts[key]<3:f.write(line[:340]+'\n')
                if 'IRQ' not in line:self.tail.append(line[:240])
class Instance:
    def __init__(self,folder,board,level,shift,config,backup,extra=()):
        exe=PEER/'out'/board
        probe=PEER/'out'/'cp-watch9.so'
        assert digest(IMAGE)==SHA
        self.folder=folder
        self.samples=[]
        self.meta=dict(image=SHA,board=board,executable=digest(exe),observer=digest(probe),
            isolation='CP only',external_exposure=False,service_emulator=False,ap=False,level=level,shift=shift,
            config=config,backup=backup,launcher=digest(Path(__file__)))
        args=[str(exe),'-M','none','-cpu','cortex-a53,aarch64=off,cntfrq=24000000','-smp','4','-m','256M',
            '-accel','tcg,thread=single','-nodefaults','-display','none','-nic','none','-qmp','stdio','-S',
            '-icount',f'shift={shift},align=off,sleep=on','-plugin',str(probe)+','+str(level),
            '-d','int,guest_errors,unimp','-device','loader,addr=0x108000,force-raw=on,file='+str(IMAGE)]
        for i in range(4):args+=['-device',f'loader,addr=0x108000,cpu-num={i}']
        self.inputs={0x108000:IMAGE}
        if config:
            assert digest(CONFIG)==CONFIG_SHA
            self.inputs[0x100000]=CONFIG
            args+=['-device','loader,addr=0x100000,force-raw=on,file='+str(CONFIG)]
        if backup:
            backup_data=factory()
            selected=PP
            if backup=='cp':
                selected=folder/'cp-factory.bin'
                selected.write_bytes(backup_data[0xef000:])
                assert digest(selected)=='c34ca8217e45d192d411e7c459fd6ce25cc5ca95e6c3129e61bb0c6155f04b2d'
            elif backup=='local':
                layout,descriptor=cp_layout()
                self.meta['descriptor']=descriptor
                selected=folder/'cp-first.bin'
                selected.write_bytes(layout)
                address=descriptor['0x182']-0x800000000
                if DMM.stat().st_size>descriptor['0x183'] or digest(DMM)!=DMM_SHA:
                    raise ValueError('unexpected DMM configuration')
                self.inputs[address]=DMM
                args+=['-device',f'loader,addr={address:#x},force-raw=on,file='+str(DMM)]
            self.meta['pp']=dict(record=backup,sha256=PP_SHA)
            self.inputs[0x4000000]=selected
            args+=['-device','loader,addr=0x4000000,force-raw=on,file='+str(selected)]
        args+=['-chardev','file,id=cp7uart,path=uart.log',*extra]
        self.q=subprocess.Popen(args,cwd=folder,stdout=subprocess.PIPE,stdin=subprocess.PIPE,stderr=subprocess.PIPE,
                              text=True,encoding='utf8',errors='replace')
        self.log=Log(self.q,folder)
        self.timeout=threading.Timer(36,self.q.kill)
        self.timeout.daemon=True
        self.timeout.start()
    def request(self,key,**args):
        q=self.q
        q.stdin.write(json.dumps({'execute':key,'arguments':args})+'\n')
        q.stdin.flush()
        while True:
            line=q.stdout.readline()
            if not line:raise RuntimeError('CP exited')
            row=json.loads(line)
            if 'return' in row:return row['return']
            if 'error' in row:raise RuntimeError(row)
    def hmp(self,s,cpu=0):return self.request('human-monitor-command',**{'command-line':s,'cpu-index':cpu})
    def start(self,duration):
        self.meta['requested_seconds']=duration
        if 'QMP' not in self.q.stdout.readline():raise RuntimeError('CP board startup failed')
        self.request('qmp_capabilities')
        self.meta['inputs']={}
        for addr,source in self.inputs.items():
            out=self.folder/'verify.tmp'
            self.request('pmemsave',val=addr,size=source.stat().st_size,filename=str(out))
            self.meta['inputs'][hex(addr)]=dict(name=source.name,bytes=out.stat().st_size,digest=digest(out))
            assert digest(out)==digest(source)
            out.unlink()
        self.timeout.cancel()
        self.timeout=threading.Timer(duration+30,self.q.kill)
        self.timeout.daemon=True
        self.timeout.start()
        self.origin=time.monotonic()
        self.request('cont')
    def sample(self):
        regs=[]
        for i in range(4):
            row=self.hmp('info registers',i)
            regs.append(dict(re.findall(r'(R\d+|PSR)=([0-9a-fA-F]+)',row)))
        self.samples.append(dict(t=round(time.monotonic()-self.origin,4),irq=self.log.irq[:],regs=regs,
            running=self.request('query-status')['running']))
    def close(self):
        q=self.q
        try:
            if q.poll() is None:
                self.request('quit')
                q.wait(timeout=4)
        finally:
            self.timeout.cancel()
            if q.poll() is None:q.kill();q.wait()
            self.log.reader.join(3)
            self.meta.update(samples=self.samples,irq=self.log.irq,errors=self.log.counts,exit=q.returncode,
                             tail=list(self.log.tail))
            (self.folder/'result.json').write_text(json.dumps(self.meta,indent=2))
def run(a):
    if not re.fullmatch('[0-9][0-9]-[a-z0-9-]{2,36}',a.test):raise ValueError('experiment name')
    dest=HERE/'runs'/a.test
    if dest.exists():raise FileExistsError(dest)
    assert .5<=a.seconds<=715 and 0<=a.shift<=5 and a.level in (0,1,2)
    with tempfile.TemporaryDirectory(prefix='r5-cp9-') as temp:
        region=Path(temp)
        cp=Instance(region,a.board,a.level,a.shift,a.config,a.backup)
        try:
            cp.start(a.seconds)
            while True:
                remain=cp.origin+a.seconds-time.monotonic()
                if remain<=0:break
                if cp.log.tripped.wait(min(remain,.5 if a.seconds<40 else 5)):
                    cp.meta['early_stop']='first observed abort or watchdog'
                    cp.sample()
                    break
                cp.sample()
            cp.request('stop')
            cp.meta['elapsed']=round(time.monotonic()-cp.origin,5)
            cp.meta['memory']={s:cp.hmp('xp '+s) for s in ['/4wx 0x019e391c','/6wx 0x108d90','/8wx 0x3f80000',*a.peek]}
        finally:
            cp.close()
            dest.mkdir(parents=True)
            for src in region.iterdir():
                if src.name in ('cp.tsv','blocks.tsv','result.json','exceptions.log','uart.log'):
                    shutil.copyfile(src,dest/src.name)
        r=cp.meta
        print(a.test,r['elapsed'],r['irq'],(dest/'uart.log').stat().st_size,r['errors'].most_common(7))
        print('sampled',len(cp.samples),'PC',[t.get('R15')for t in cp.samples[-1]['regs']])
        assert r['exit']==0
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('test')
    p.add_argument('--seconds',type=float,default=12)
    p.add_argument('--shift',type=int,default=1)
    p.add_argument('--level',type=int,default=2)
    p.add_argument('--peek',action='append',default=[])
    p.add_argument('--config',action='store_true')
    p.add_argument('--backup',nargs='?',const='full',choices=['cp','full','local'])
    p.add_argument('--board',choices=['qemu-r5-cp7','qemu-r5-cp9'],default='qemu-r5-cp7')
    run(p.parse_args())
