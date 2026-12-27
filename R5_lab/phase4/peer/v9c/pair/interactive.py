"""WSL live control endpoint. Private bench only, no qualification or trial writes."""
from pathlib import Path
import argparse, contextlib, json, os, re, shutil, tempfile
import boot

def parameters(token, target, seconds, manual=False):
    if not re.fullmatch('user-[0-9a-f]{32}',token):
        raise ValueError('invalid session name')
    if not 60<=seconds<=3600:
        raise ValueError('live session duration')
    if (boot.B/'bench'/token).exists():
        raise FileExistsError(token)
    return boot.parser().parse_args([
        token,'--seconds',str(seconds),'--desk','manual' if manual else 'setup',
        '--cp-shift','0','--front-menu','--panel-output','--hands-on','--clv',
        '--target',target])

def verify_disk():
    if shutil.disk_usage(tempfile.gettempdir()).free<32<<30:
        raise RuntimeError('WSL requires 32 GiB of free temporary space')
    for p in (boot.APQ,boot.P/'out/qemu-r5-cp9dual'):
        if not p.is_file() or not os.access(p,os.X_OK):
            raise FileNotFoundError(p)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('token')
    p.add_argument('target')
    p.add_argument('--seconds',type=int,default=1800)
    p.add_argument('--manual-setup',action='store_true')
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    args=parameters(a.token,a.target,a.seconds,a.manual_setup)
    verify_disk()
    if a.check:
        if not re.fullmatch('[a-f0-9]{64}',args.target):raise ValueError('input digest')
        boot.verify(boot.B/'stimuli'/(args.target+'.u12'),args.target)
        for f,sha in ((boot.ram.IMAGE,boot.ram.SHA),(boot.ram.CONFIG,boot.ram.CONFIG_SHA),
                      (boot.ram.DMM,boot.ram.DMM_SHA),(boot.ram.IDT,boot.ram.IDT_SHA),
                      (boot.ram.CPIR,boot.ram.CPIR_SHA)):
            boot.verify(f,sha)
        with tempfile.TemporaryDirectory(prefix='r5-prep-')as d:
            _,meta=boot.prep(Path(d),args)
        print(json.dumps(dict(check='no QEMU launch',image=meta['archive'],desk=args.desk,
                              board=meta['executable'],target=args.target)))
        return
    with tempfile.TemporaryDirectory(prefix='r5-live-')as d,contextlib.ExitStack()as stack:
        boot.run(args,Path(d),stack,interactive=True)

if __name__=='__main__':main()
