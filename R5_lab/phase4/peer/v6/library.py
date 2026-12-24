"""Import compatible RAM experiments. No user-supplied boot arguments or host executables."""
from pathlib import Path
from contextlib import contextmanager
import os,hashlib,re,json,subprocess,tempfile,shutil,mmap
from stock import check,digest
from v6.ext import app_identity,elf,LENGTH
from v6.firmware import choose,LIB,BASE,V5,TITLES
SIZE=515853824
AT=966296
PREFIX='f243313983ac38216cfd093e2bd6a116460af525f42c999e02ff633b0f8da15e'
SUFFIX='ef467b8ebb6c9ae56d1cd2bce66ab0f27b270d4442e855707f5ab9ac2ce7b601'

def candidates():
    for key in TITLES:
        try:yield choose(key)
        except (OSError,ValueError,KeyError,TypeError):continue
    if LIB.is_dir():
        for path in sorted(LIB.glob('*.json')):
            try:yield choose('local-'+path.stem)
            except (OSError,ValueError,KeyError,TypeError):continue

def inspect_image(path):
    check(path.stat().st_size==SIZE,'需要本项目格式的 4.00 CPIO 启动镜像')
    with path.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as blob:
        with memoryview(blob) as v:
            check(hashlib.sha256(v[:AT]).hexdigest()==PREFIX and
                  hashlib.sha256(v[AT+LENGTH:]).hexdigest()==SUFFIX,
                  '引导环境不兼容。仅支持替换 images/apps 分区')
            with v[AT:AT+LENGTH] as disk:
                return app_identity(disk)

def attach(partition,target):
    check(partition.stat().st_size==LENGTH,'需要 4.00 格式的 410652672 字节应用分区')
    with choose('stock').path.open('rb') as base,target.open('xb') as dst:
        dst.write(base.read(AT))
        with partition.open('rb') as src:shutil.copyfileobj(src,dst,2**20)
        base.seek(AT+LENGTH)
        shutil.copyfileobj(base,dst,2**20)

@contextmanager
def prepare(path,title='',template='stock'):
    path=Path(path)
    check(not str(path).startswith(('\\\\','//')) and path.is_file() and not path.is_symlink(),'请选择本地常规文件')
    size=path.stat().st_size
    kind=path.suffix.lower()
    check(size in (SIZE,LENGTH) or (kind=='.so' and size<=160*1024**2),
          '文件不兼容。可选 .cpio、nflasha15 应用分区或 appFw.so，无法直接启动 DAT 升级包')
    title=re.sub(r'[^\w .·()（）+\-]','_',title.strip() or path.stem)[:42]
    check(title and not title.isspace(),'请给实验镜像命名')
    LIB.mkdir(exist_ok=True,parents=True)
    check(not LIB.is_symlink() and LIB.resolve()==LIB,'实验镜像目录异常')
    with tempfile.TemporaryDirectory(dir=LIB,prefix='stage_') as name:
        tmp=Path(name)
        out=tmp/'image.cpio'
        expected=''
        if kind=='.so':
            check(template in TITLES,'请选择一个内置模板作为应用的资源来源')
            with path.open('rb') as f:elf(f.read(64),size)
            shutil.copyfile(path,tmp/'appFw.so')
            expected=digest(tmp/'appFw.so')
            cmd=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec','python3','-B',
                 'R5_lab/phase4/peer/v6/repack.py',tmp.name,template]
            try:
                result=subprocess.run(cmd,cwd=BASE.parents[2],stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT,timeout=260,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            except subprocess.TimeoutExpired as e:raise ValueError('应用打包超时') from e
            check(result.returncode==0,'应用打包失败，请检查可用空间和 WSL 环境\n'+
                  result.stdout[-360:].decode('utf8','replace'))
            attach(tmp/'apps.ext2',out)
        elif size==LENGTH:
            attach(path,out)
        else:
            shutil.copyfile(path,out)
        app=inspect_image(out)
        if expected:check(app==expected,'应用回读校验失败')
        sha=digest(out)
        meta=dict(base=V5,ap=app,title=title,sha256=sha)
        if expected:meta['template']=choose(template).sha
        yield out,meta

def install(path,title='',template='stock'):
    with prepare(path,title,template) as (out,meta):
        sha=meta['sha256']
        for boot in candidates():
            same_app=False
            if 'template' in meta and meta['ap']==boot.ap:
                parent=boot.sha if boot.key in TITLES else json.loads(boot.path.with_suffix('.json').read_bytes()).get('template')
                same_app=meta['template']==parent
            if sha==boot.sha or same_app:
                check(digest(boot.path)==boot.sha and inspect_image(boot.path)==boot.ap,'已有镜像内容损坏，请检查固件目录')
                return boot
        manifest=out.with_suffix('.json')
        manifest.write_text(json.dumps(meta,indent=2),encoding='ascii')
        dest=LIB/(sha+'.cpio')
        if dest.exists() or dest.with_suffix('.json').exists():raise ValueError('同名镜像已存在，请检查清单')
        os.rename(out,dest)
        os.rename(manifest,dest.with_suffix('.json'))
        return choose('local-'+sha)

