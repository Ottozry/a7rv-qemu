"""Check the actual boot inputs and the stock files inside the final newc."""
import hashlib
import json
import mmap
from pathlib import Path
import stat
from peer_profiles import SCREENS,DIALS,LINKS,BODY,ALL_FILES,USB_POWER,VENDOR_INIT,BLOCKS

HERE=Path(__file__).resolve().parent
FW=HERE.parents[2]/'固件解包_A7R5_4.00'
KERNEL='fs/nflasha3/vmlinux.bin'
AV='fs/nflasha3/av-cam.bin'

def digest(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def check(ok,detail):
    if not ok:raise ValueError(detail)

def newc(blob):
    seen=set()
    pos=0
    while True:
        header=blob[pos:pos+110]
        check(len(header)==110 and header[:6]==b'070701',('bad header',pos))
        fields=[int(header[i:i+8],16) for i in range(6,110,8)]
        mode,uid,gid=fields[1:4]
        size,n=fields[6],fields[11]
        pos+=110
        check(n>0 and pos+n<=len(blob) and blob[pos+n-1]==0,'name')
        name=blob[pos:pos+n-1].decode()
        pos=(pos+n+3)&~3
        if name=='TRAILER!!!':
            check(size==0 and not any(blob[pos:]),'trailing data')
            return
        check(pos+size<=len(blob) and name not in seen,('duplicate or short',name))
        seen.add(name)
        yield name,mode,uid,gid,pos,size
        pos=(pos+size+3)&~3

def audit(profile='screen'):
    if profile not in SCREENS:raise ValueError(profile)
    if profile in BLOCKS:
        from media.audit import archive
        return archive(profile)
    sha={s[66:]:s[:64] for s in (FW/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()}
    def original(rel):
        check(digest(FW/rel)==sha[rel],rel)
        return sha[rel]
    result=dict(kernel=original(KERNEL),av_camera=original(AV))
    expected={}
    for num,prefix in ((7,''),(15,'usr/')):
        rel=f'fs/nflasha{num}_manifest.json'
        original(rel)
        rows=json.loads((FW/rel).read_bytes())['entries_meta']
        for row in rows:
            if row['kind'] in ('file','symlink'):
                name=prefix+row['path'].lstrip('/')
                check(name not in expected,'collision '+name)
                expected[name]=row
    archive=HERE/'build'/(profile+'.cpio')
    meta=json.loads(archive.with_suffix('.json').read_bytes())
    result['ramfs']=digest(archive)
    check(archive.stat().st_size==meta['size'] and result['ramfs']==meta['sha256'],'ramfs')
    files=links=elfs=0
    programs={}
    devices=dict(meta['devices'])
    devices['init']=meta['init_sha256']
    with archive.open('rb') as handle,mmap.mmap(handle.fileno(),0,access=mmap.ACCESS_READ) as blob:
        for name,mode,uid,gid,pos,size in newc(blob):
            if name not in devices and name not in expected:continue
            with memoryview(blob)[pos:pos+size] as data:
                h=hashlib.sha256(data).hexdigest()
                if name in devices:
                    check(h==devices.pop(name),name)
                if name not in expected:continue
                row=expected.pop(name)
                check((mode,uid,gid,size)==(int(row['mode'],8),row['uid'],row['gid'],row['size']),('metadata',name))
                if row['kind']=='file':
                    check(stat.S_ISREG(mode) and h==row['sha256'],name)
                    if data[:4]==b'\x7fELF':elfs+=1
                    files+=1
                    if Path(name).name in ('im.elf','bootin.elf','busybox','input.ko','appFw.so',
                                            'libObj.so','libgpe.so','libBTUtils.so','libbackup.so'):
                        programs[name]=h
                else:
                    check(stat.S_ISLNK(mode) and data.tobytes().decode()==row['link_target'],name)
                    links+=1
    # rootfs/services.py omits exactly four drivers for the absent USB power hardware.
    omitted=set() if profile in ALL_FILES else {'usr/kmod/'+m+'.ko' for m in USB_POWER}
    check(set(expected)==omitted and not devices,('missing',list(expected)[:5],list(devices)[:5]))
    result['omitted_usb_power_modules']=sorted(omitted)
    check(files==969-len(omitted) and elfs==567-len(omitted) and links==156 and len(programs)==9,'incomplete vendor tree')
    result.update(stock_files=files,stock_links=links,stock_elf=elfs,programs=programs,
                  desktop=digest(HERE/'out'/('qemu-r5-ports' if profile in VENDOR_INIT else
                                      'qemu-r5-controllers' if profile in ALL_FILES else
                                      'qemu-r5-body' if profile in BODY else
                                      'qemu-r5-station' if profile=='station' else
                                      'qemu-r5-vlink' if profile in LINKS else
                                      'qemu-r5-dial' if profile in DIALS else 'qemu-r5-desktop')))
    return result

if __name__=='__main__':
    import sys
    profile='body' if '--body' in sys.argv else 'station' if '--system' in sys.argv else 'full' if '--full' in sys.argv else 'dial' if '--dial' in sys.argv else 'screen'
    print(json.dumps(audit(profile),indent=2))
