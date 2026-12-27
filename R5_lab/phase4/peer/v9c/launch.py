"""A7R V v0.9. Windows entry for the cold dual board and LCD archive."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import time
import uuid

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[3]
PEER = BASE.parent
DEFAULT = '0043d2bd139499e81489dd18b1bdd90cb54d52c76b62e500dc33650f7c42cd6a'
PROFILE = BASE/'release.json'
BACKEND = 'R5_lab/phase4/peer/v9c/pair/interactive.py'
WSL = ['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec','python3','-B',BACKEND]
CREATE = getattr(sp, 'CREATE_NO_WINDOW', 0)

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for part in iter(lambda:f.read(4194304),b''):h.update(part)
    return h.hexdigest()

def verify(profile,target):
    if not re.fullmatch('[0-9a-f]{64}',target):
        raise ValueError('场景标识须为 target.py 给出的 64 位十六进制数。')
    table=dict(profile['runtime'])
    table['v9c/stimuli/'+target+'.u12']=target
    for name,want in table.items():
        path=(PEER/name).resolve()
        if PEER not in path.parents or digest(path)!=want:
            raise ValueError(f'与已核验版本不符，请检查 {name}')
    return len(table)

def backend(token,target,seconds,manual,check):
    args=[*WSL,token,target,'--seconds',str(seconds)]
    if manual:args.append('--manual-setup')
    if check:args.append('--check')
    return args

def finish(folder,process):
    # A user may close Tk while WSL is preparing the reset image.
    # Wait for *our* endpoint. Never terminate a distro or unrelated QEMU.
    while process.poll() is None:
        if (folder/'switch.in').is_file():
            try:
                with (folder/'stop.in').open('xb') as h:h.write(b'1\n')
            except FileExistsError:pass
            return process.wait()
        time.sleep(.2)
    return process.returncode

def archive(profile):
    name=profile['run']
    if not re.fullmatch(r'[0-9]{3}-[a-z0-9-]+',name):
        raise ValueError('归档标识无效')
    folder=BASE/'runs'/name
    if digest(folder/'result.json')!=profile['result_sha256']:
        raise ValueError('归档清单不匹配')
    return folder

def main():
    from display import panel_window as ui
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--replay',action='store_true',help='按顺序浏览原始 LCD 采样，离线运行')
    p.add_argument('--check',action='store_true',help='检查依赖，完整准备启动参数，不启动虚拟机')
    p.add_argument('--manual-setup',action='store_true',help='手动完成初始设置')
    p.add_argument('--seconds',type=int,default=1800,help='最长的宿主运行时间，60 至 3600 秒')
    p.add_argument('--target',default=DEFAULT,help='target.py 的本地场景标识')
    a=p.parse_args()
    profile=json.loads(PROFILE.read_bytes())
    if a.replay:
        folder=archive(profile)
        n,h=ui.check_replay(folder)
        if h!=profile['panel_sha256'] or n!=profile['samples']:
            raise ValueError('面板帧清单与验收归档不匹配')
        if a.check:print('LCD',n,'RGB888',h)
        else:ui.replay(folder)
        return 0
    if not 60<=a.seconds<=3600:p.error('运行时间须在 60 至 3600 秒内')
    count=verify(profile,a.target)
    token='user-'+uuid.uuid4().hex
    folder=BASE/'bench'/token
    args=backend(token,a.target,a.seconds,a.manual_setup,a.check)
    if a.check:
        import tkinter
        print(f'本机文件校验 {count} 项，Tk {tkinter.TkVersion}',flush=True)
        result=sp.run(args,cwd=ROOT,creationflags=CREATE,timeout=120,capture_output=True)
        if result.returncode:
            print(result.stderr[-1500:].decode('utf8','replace'),file=sys.stderr)
            return result.returncode
        seen=json.loads(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else b'{}')
        if (seen.get('check')!='no QEMU launch' or seen.get('target')!=a.target or
            seen.get('board')!=profile['runtime']['out/qemu-r5-ap9dual'] or
            seen.get('image')!=profile['ap_private_image']):
            raise ValueError('临时启动镜像与验收版本不一致')
        print('WSL 镜像和光场校验通过，未启动虚拟机。',seen['image'])
        return 0
    (BASE/'bench').mkdir(exist_ok=True)
    log=folder.with_suffix('.log')
    print('本次运行目录',folder,flush=True)
    with log.open('xb') as output:
        process=sp.Popen(args,cwd=ROOT,stdin=sp.DEVNULL,stdout=output,stderr=sp.STDOUT,
                         creationflags=CREATE)
        try:ui.run(folder,process)
        finally:rc=finish(folder,process)
    if rc:
        print('启动或运行失败，请查看',log,file=sys.stderr)
        print(log.read_bytes()[-1800:].decode('utf8','replace'),file=sys.stderr)
    return rc

if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,OSError,ImportError,KeyError,sp.SubprocessError) as e:
        print('A7R V v0.9 启动失败',e,file=sys.stderr)
        sys.exit(2)
