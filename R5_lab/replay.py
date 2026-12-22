"""Windows entry point for the isolated A7RV lab. No file/device passthrough."""
from pathlib import Path
import os,subprocess as sp,sys,argparse,json,hashlib
lab=Path(__file__).resolve().parent
def invoke(*args):
    sp.run([sys.executable,'-B','-X','utf8',*args],cwd=lab,check=True)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('profile',choices=('full','probe','property','menu','mounted','stage1','verify'),nargs='?',default='full')
    parser.add_argument('--build',action='store_true')
    a=parser.parse_args()
    name=a.profile
    if name=='verify':invoke('boot/evidence.py');return 0
    if name=='stage1':invoke('stage1/run.py');return 0
    if os.name!='nt':
        raise SystemExit('Use Windows Python from this installation.')
    small=name in ('full','probe')
    archive=lab/'rootfs/out'/f'{name}.cpio'
    if a.build or not archive.exists():
        if small:invoke('rootfs/build.py')
        else:invoke('rootfs/services.py',name)
    detail=json.loads(((archive.parent/'build.json') if small else archive.with_suffix('.json')).read_text())
    if small:detail=detail['archives'][archive.name]
    with archive.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=detail['sha256']:
            raise SystemExit('RAM disk hash differs. Rebuild with --build.')
    cmd=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec','env','R5_QEMU11='+('0' if small else '1'),
         'python3','-B','boot/run.py',name]
    code=sp.run(cmd,cwd=lab,timeout=165).returncode
    if code==2:print('原厂应用出现异常，已停止虚拟机并保留日志。')
    elif code==3:print('观察窗口结束，未见完成标记。')
    elif code==0 and not small:print('采样完成。串口结果不能确认已出现菜单画面。')
    return code
if __name__=='__main__':sys.exit(main())
