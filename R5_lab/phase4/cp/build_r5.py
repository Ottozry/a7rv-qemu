"""R5 4.00 QEMU-only target of the public a7c2-qemu virtual event transport.

Compiles sources and runs userspace fixture tests. Does not load any module.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJ = HERE.parents[2]
SRC = HERE/'source/cp-transport'
TARGET = HERE/'r5/source/cp-transport'
OUT = HERE/'out'
STOCK = PROJ/'固件解包_A7R5_4.00'
EXPECTED = b'4.9.337-scel SMP preempt mod_unload aarch64'
NEEDED = {b'osal_reg_public', b'osal_free_msg', b'osal_get_msg_src'}

def require(value, label):
    if not value:
        raise RuntimeError(label)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def shape(p):
    b=p.read_bytes()
    require(b.startswith(b'\x7fELF\x02\x01') and struct.unpack_from('<HH',b,16)==(1,183),p.name)
    base=struct.unpack_from('<Q',b,40)[0]
    step,num,idx=struct.unpack_from('<HHH',b,58)
    sections=[struct.unpack_from('<IIQQQQIIQQ',b,base+i*step) for i in range(num)]
    def buf(s):
        return b[s[4]:s[4]+s[5]]
    strs=buf(sections[idx])
    tables={strs[s[0]:].split(b'\0',1)[0]:s for s in sections}
    desc=tables[b'.gnu.linkonce.this_module']
    require(desc[5]==768 and desc[8]==64 and buf(desc)[24:].split(b'\0',1)[0]==p.stem.encode(),'unexpected module layout')
    rel=tables[b'.rela.gnu.linkonce.this_module']
    sym=sections[rel[6]]
    strings=buf(sections[sym[6]])
    init=[]
    for off,info,_ in struct.iter_unpack('<QQq',buf(rel)):
        n=struct.unpack_from('<I',buf(sym),(info>>32)*sym[9])[0]
        if strings[n:].split(b'\0',1)[0]==b'init_module':
            init.append(off)
    require(init==[344],'initialization metadata differs')
    require(b'vermagic='+EXPECTED in buf(tables[b'.modinfo']).split(b'\0'),'unexpected kernel ABI')
    require(b'__versions' not in tables,'unexpected ABI symbol versions')
    if p.stem=='osal_uipc':
        require(NEEDED <= set(buf(tables[b'__ksymtab_strings']).split(b'\0')),'missing OSAL exports')

def main():
    os.chdir(HERE)
    refs=set((PROJ/'R5_lab/reference/repo-manifest.txt').read_text().splitlines())
    for fn in ('build.py','descriptor.S','test_transport.c','test_build.py','transport.c','README.md'):
        p=SRC/fn
        require(sha(p)+'  '+str(p.relative_to(HERE)) in refs,'upstream '+fn)
    for file in ['LICENSE','source/persistent-flash/COPYING']:
        require(sha(HERE/file)+'  '+file in refs,file)
    receipts=set((STOCK/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines())
    stock={}
    for name in ['osal_uipc','utimer','osal_utm','backup','grm_ma']:
        p=STOCK/'fs/nflasha15/kmod'/(name+'.ko')
        stock[name]=sha(p)
        require(stock[name]+'  '+str(p.relative_to(STOCK)) in receipts,name)
        shape(p)
    kernel=STOCK/'fs/nflasha3/vmlinux.bin'
    stock['kernel']=sha(kernel)
    require(stock['kernel']+'  fs/nflasha3/vmlinux.bin' in receipts,'kernel')
    raw=kernel.read_bytes()
    for symbol in (b'printk',b'_raw_spin_lock_irqsave',b'_raw_spin_unlock_irqrestore'):
        require(b'\0'+symbol+b'\0' in raw,'missing expected kernel symbol')
    TARGET.mkdir(parents=True,exist_ok=True)
    OUT.mkdir(exist_ok=True)
    os.environ.update(TMPDIR=str(OUT),PYTHONDONTWRITEBYTECODE='1')
    for name in ('build.py','descriptor.S','transport.c','test_transport.c','test_build.py'):
        data=(SRC/name).read_bytes()
        if name=='descriptor.S':
            require(data.count(b'4.9.337-scel+')==1,'expected ABI declaration')
            data=data.replace(b'4.9.337-scel+',b'4.9.337-scel')
        if name=='build.py':
            data=data.replace(b'4.9.337-scel+',b'4.9.337-scel').replace(b'original 2.01 kernel ABI',b'R5 4.00 kernel ABI')
        (TARGET/name).write_bytes(data)
    test=OUT/'test_transport'
    subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-pthread','-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer',str(TARGET/'test_transport.c'),'-o',str(test)],check=True)
    completed=subprocess.run([str(test)],capture_output=True,text=True,timeout=15)
    require(completed.returncode==0 and 'reserved_failure_slot=1' in completed.stdout,completed.stderr)
    print(completed.stdout.strip())
    def build():
        return Path(subprocess.check_output([sys.executable,'-B',str(TARGET/'build.py')],text=True).strip())
    built=build()
    require(build()==built,'cache path')
    shape(built)
    result=OUT/'sony_virtual_cp_transport.ko'
    result.write_bytes(built.read_bytes())
    require(sha(built)==sha(result),'output readback')
    report={'target':'A7RV 4.00 isolated QEMU only','kernel':EXPECTED.decode(),
            'source':'https://github.com/chocotan/a7c2-qemu/tree/main/source/cp-transport',
            'upstream_manifest_verified':True,'stock_inputs':stock,'unchanged_transport_C_sha256':sha(SRC/'transport.c'),
            'license':'GPL-2.0-only','module_sha256':sha(result),'fixture':completed.stdout.strip(),
            'cached_build_reused':True,'build_record':str(built.parent.relative_to(HERE)/'build.json'),
            'original_CP_executed':False,'business_responses':False,'loaded_by_this_script':False}
    (OUT/'check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['module_sha256'], result.relative_to(HERE))
if __name__=='__main__':
    main()
