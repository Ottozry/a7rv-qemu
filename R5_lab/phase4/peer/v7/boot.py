"""Standalone boot of the stock camera CP in a private 4-core ARM machine."""
import argparse, hashlib, json, re, subprocess, tempfile, threading, time
from pathlib import Path
DIR=Path(__file__).resolve().parent
PEER=DIR.parent
IMAGE=next(PEER.parents[2].glob('*_A7R5_4.00'))/'fs/nflasha8/cpapp-b.bin'
SHA='3269bf62426339791fcfbe8529698cd4accbe6c3d2ea61cd7c368a90ab7ee7c8'
RESOURCE=IMAGE.with_name('cpImg.dat')
RESOURCE_SHA='3b1ecf5bd0ee8359eb9c592a2802967b8f3427b89e1715fb286c82cb8071b098'
PAGES=((0x1570000,0x3000),(0x1721000,0x1000),(0x1774000,0x4000),
       (0x1954000,0x1000),(0x1a3c000,0x4000))
def run(cpu='cortex-a53,aarch64=off,cntfrq=24000000',duration=1.0,extra=(),dump=(),verbose=False,shift=None,collect=None,cancel=None):
    image=IMAGE.read_bytes()
    if hashlib.sha256(image).hexdigest()!=SHA:raise ValueError('stock cpapp-b image mismatch')
    with tempfile.TemporaryDirectory(prefix='r5boot-') as tmp:
        log=Path(tmp)/'trace'
        uart=Path(tmp)/'uart'
        args=[str(PEER/'out/qemu-r5-cp7'),'-M','none','-cpu',cpu,'-smp','4','-m','256M',
              '-accel','tcg,thread=multi','-nodefaults','-display','none','-nic','none',
              '-qmp','stdio','-S','-d','in_asm,int','-D',str(log),'-device',
              'loader,addr=0x108000,force-raw=on,file='+str(IMAGE)]
        for i in range(4):args+=['-device',f'loader,addr=0x108000,cpu-num={i}']
        args+=['-chardev','file,id=cp7uart,path='+str(uart),*extra]
        if shift is not None:
            args[args.index('tcg,thread=multi')]='tcg,thread=single'
            args+=['-icount','shift='+str(shift)+',align=off,sleep=off']
        if cancel and cancel.is_set():raise InterruptedError('CP startup cancelled')
        q=subprocess.Popen(args,stdout=subprocess.PIPE,stdin=subprocess.PIPE,text=True)
        timer=threading.Timer(26 if duration is None else duration+15,q.kill)
        timer.daemon=True
        timer.start()
        def do(key,**args):
            q.stdin.write(json.dumps({'execute':key,'arguments':args})+'\n')
            q.stdin.flush()
            while True:
                row=json.loads(q.stdout.readline())
                if 'return' in row:return row['return']
                if 'error' in row:raise RuntimeError(row)
        def hmp(s):return do('human-monitor-command',**{'command-line':s})
        try:
            hello=q.stdout.readline()
            if 'QMP' not in hello:raise RuntimeError('CP board startup failed')
            do('qmp_capabilities')
            samples=[]
            start=time.monotonic()
            slices=([.12,.45]+[.18]*280) if duration is None else [duration*f for f in (.1,.4,.5)]
            idle=0
            fast=False
            for seconds in slices:
                do('cont')
                # CPU0 services periodic timer IRQs. Sample more often once
                # the secondary cores are idling. Require two independent
                # all-core observations, allowing intervening interrupts.
                if fast:seconds=.045
                if cancel is None:time.sleep(seconds)
                elif cancel.wait(seconds):raise InterruptedError('CP startup cancelled')
                do('stop')
                regs=[]
                for i in range(4):
                    r=do('human-monitor-command',**{'command-line':'info registers','cpu-index':i})
                    regs.append(dict(re.findall(r'((?:R|X)\d+|P?C|PSR)=([0-9a-fA-F]+)',r)))
                samples.append(regs)
                if verbose:print(' '.join(x.get('R15',x.get('PC','?')) for x in regs))
                if duration is None:
                    waiting=sum(x.get('R15')=='005cc278' for x in regs)
                    fast=fast or waiting>=3
                    if waiting==4:
                        idle+=1
                        if idle>=2:break
                    if log.stat().st_size>48_000_000 or time.monotonic()-start>20:break
            elapsed=time.monotonic()-start
            mem={s:hmp('xp '+s) for s in dump}
            if collect is not None:
                for addr,size in PAGES:
                    f=Path(tmp)/f'c{addr:x}.bin'
                    do('pmemsave',val=addr,size=size,filename=str(f))
                    collect[addr]=f.read_bytes()
            do('quit')
            q.wait(timeout=3)
        finally:
            timer.cancel()
            if q.poll() is None:q.kill();q.wait()
            q.stdin.close()
            q.stdout.close()
        if log.stat().st_size>50_000_000:raise RuntimeError('CP trace limit')
        trace=log.read_text(errors='replace')
        if verbose:
            print(r[:175],str(mem)[:700])
            print('log',len(trace),''.join(re.findall(r'^0x00[1-9a-f].+\n',trace,re.M)[-9:]))
            print(re.findall(r'Taking exception[^\n]*\n[^\n]*\n[^\n]*\n[^\n]*',trace)[:2])
        pcs={int(x,16) for x in re.findall(r'^0x([0-9a-fA-F]+):',trace,re.M)}
        from collections import Counter
        exceptions=Counter(re.findall(r'Taking exception ([^\n]+)',trace))
        with uart.open('rb') as fp:serial=fp.read(8192).decode('ascii','replace')
        faults=Counter(re.findall(r'DFAR (0x[0-9a-f]+)',trace))
        if verbose:print(exceptions.most_common(6),faults.most_common(4),repr(serial[:400]))
        row={'sha256':SHA,'cpu':cpu,'seconds':round(elapsed,3),'shift':shift,'samples':samples,'memory':mem,'exceptions':exceptions,
             'uart':serial,'faults':faults,'translated_addresses':len(pcs),'milestones':{hex(a):a in pcs for a in (0x108000,0x108398,0x5f0a50)},
             'tail':trace[-1320:]}
        return row

def devices(path,cancel=None):
    """Run the stock image until all four processors have entered the
    RTOS WFI loop. No persistent dump and no entry or code substitution."""
    pages={}
    row=run(duration=None,shift=1,collect=pages,cancel=cancel,dump=('/6wx 0x108d90','/4wx 0x1570000','/2wx 0x1774e9c'))
    row['pages']={hex(k):hashlib.sha256(v).hexdigest() for k,v in pages.items()}
    row['board']=hashlib.sha256((PEER/'out/qemu-r5-cp7').read_bytes()).hexdigest()
    row['idle_samples']=[i for i,regs in enumerate(row['samples']) if len(regs)==4 and
                         all(x.get('R15')=='005cc278' for x in regs)]
    row['rtos_idle']=len(row['idle_samples'])>=2 and row['idle_samples'][-1]==len(row['samples'])-1
    row['scope']='RTOS init, device objects and address translation for isolated ARM exposure and graphics jobs'
    row['full_device_boot']=False
    (path/'cp-boot.json').write_text(json.dumps(row,indent=2)+'\n')
    if (not all(row['milestones'].values()) or row['faults'] or not row['rtos_idle']
            or any(not row['exceptions'].get(f'5 [IRQ] on CPU {i}') for i in range(4))
            or any('IRQ' not in k and 'SVC' not in k for k in row['exceptions'])):
        raise RuntimeError('CP startup incomplete, see cp-boot.json')
    return pages
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--cpu',default='cortex-a53,aarch64=off,cntfrq=24000000')
    parser.add_argument('--duration',type=float,default=1.)
    parser.add_argument('--shift',type=int)
    parser.add_argument('--dump',action='append',default=[])
    parser.add_argument('--record',type=Path)
    a=parser.parse_args()
    stats=run(a.cpu,a.duration,dump=a.dump,verbose=True,shift=a.shift)
    print(stats['translated_addresses'],stats['milestones'])
    if a.record:a.record.write_text(json.dumps(stats,indent=2)+'\n')
