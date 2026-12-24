"""WSL helper for an offline app library import into a copy of a known good template."""
import re,sys,subprocess,tempfile,shutil
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from v6.firmware import TITLES,choose
from v6.ext import LENGTH,elf
from stock import digest,check

def repack(token,model):
    check(re.fullmatch('stage_[a-z0-9_]{8}',token) and model in TITLES,'invalid request')
    folder=here/'images'/token
    check(folder.resolve()==folder and folder.is_dir(),'invalid staging area')
    source=folder/'appFw.so'
    check(source.is_file() and not source.is_symlink(),'missing application')
    with source.open('rb') as f:elf(f.read(64),source.stat().st_size)
    base=choose(model)
    check(digest(base.path)==base.sha,'unexpected template')
    with tempfile.TemporaryDirectory(prefix='r5-file-') as tmp:
        work=Path(tmp)
        shutil.copyfile(source,work/'appFw.so')
        file=work/'copy.ext2'
        with base.path.open('rb') as src,file.open('xb') as dst:
            src.seek(966296)
            for i in range(0,LENGTH,1024**2):
                dst.write(src.read(min(1024**2,LENGTH-i)))
        check(file.is_file() and file.stat().st_nlink==1 and file.stat().st_size==LENGTH,'invalid image')
        # All names are constants. No mounts, guest code, or caller-supplied commands.
        entries=['rm /lib/appFw.so','write appFw.so /lib/appFw.so','sif /lib/appFw.so mode 0100555',
                 'sif /lib/appFw.so uid 57285','sif /lib/appFw.so gid 1000']
        subprocess.run(['debugfs','-w','-f','-','copy.ext2'],cwd=work,text=True,
                       input='\n'.join(entries)+'\n',check=True,timeout=100)
        subprocess.run(['e2fsck','-fn','copy.ext2'],cwd=work,check=True,timeout=100)
        with file.open('rb') as src,(folder/'apps.ext2').open('xb') as dst:
            shutil.copyfileobj(src,dst,2**20)

if __name__=='__main__':repack(*sys.argv[1:])

