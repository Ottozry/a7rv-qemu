"""Inspect the read-only volumes inside the actual startup carrier.

This verifier parses the guest ext2 bytes in place, including case-sensitive
paths and links. It does not need a driver, mount, service or Linux on the host.
"""
import hashlib,json,mmap,stat
from pathlib import PurePosixPath
from .pack import P,IMAGES,hashes,FW,check,digest,newc
from build_app import inspect_ext2, IMAGE_SHA, META_SHA
from build import MANIFEST_HASH
from peer_profiles import BLOCKS,FSTAB,ENDPOINT

EXPECTED={
 'boot':'8a1ac5c8494fe6b4b8b46d46f88d11272fe42091bc4ce28393dc9eae6a0e649d',
 'root':'f6229c7e166ed54ebdd8a867b31b60af25e971788091cc12f365f2ab12d060d4',
 'apps':IMAGE_SHA,
 'sys':'7f5a573ce2d491035238f3a676562b49ae51eb6f21e4f6e92bacf4793f7bdce4',
 'cp':'a625468fbbd6b0e053e1974a3a0f7e9b9151bc88aaf6261aea21813f9e1f8f46',
}
PROGRAMS={'im.elf','bootin.elf','busybox','input.ko','appFw.so','libObj.so',
          'libgpe.so','libBTUtils.so','libbackup.so'}
BOARDS={'insmod_drv1','insmod_drv2','setup_console','fstab','fstab.ext'}
CORE=('sbin/init','sbin/init2','sbin/initrc/setup_nflash','sbin/initrc/setup_rootfs',
      'sbin/initrc/fstab.root','sbin/initrc/insmod_drv1','sbin/initrc/insmod_drv2',
      'sbin/initrc/setup_console','sbin/initrc/setup_shielding','sbin/initrc/setup_cpuset_CPU3',
      'sbin/initrc/fstab','sbin/initrc/fstab.ext')
def sha(b):
    return hashlib.sha256(b).hexdigest()

def ext(tag,b,report):
    num,group,root,manifest={'boot':(None,1280,'',None),
        'root':(7,1280,'',MANIFEST_HASH),'apps':(15,2048,'usr',META_SHA)}[tag]
    items=inspect_ext2(b,EXPECTED[tag],group,root)
    report['inodes'][tag]=len(items)
    if tag in ('boot','root'):
        report['scripts'][tag]={p:sha(items['/'+p].data)for p in CORE}
    if num is None:
        check(len(items)==154 and stat.S_ISDIR(items['/rootfs'].mode),'initrd')
        return
    src=FW/'fs'/f'nflasha{num}_manifest.json'
    check(digest(src)==manifest,'unexpected manifest')
    rows=json.loads(src.read_bytes())['entries_meta']
    check(len(rows)==len(items),'ext2 count')
    for row in rows:
        name=root+row['path']
        node=items.pop(name)
        data=node.data
        check((node.mode,node.uid,node.gid,len(data))==(int(row['mode'],8),
              row['uid'],row['gid'],row['size']),name+' inode')
        if row['kind']=='file':
            check(stat.S_ISREG(node.mode) and sha(data)==row['sha256'],name)
            report['stock_files']+=1
            report['stock_elf']+=data.startswith(b'\x7fELF')
            if PurePosixPath(name).name in PROGRAMS:
                report['programs'][name.lstrip('/')]=row['sha256']
        elif row['kind']=='symlink':
            check(stat.S_ISLNK(node.mode) and data==row['link_target'].encode(),name)
            report['stock_links']+=1
        else:
            check(row['kind']=='dir' and stat.S_ISDIR(node.mode),name)
    check(not items,'extra files')

def archive(profile):
    check(profile in BLOCKS,profile)
    p=P/'build'/(profile+'.cpio')
    meta=json.loads(p.with_suffix('.json').read_bytes())
    original=hashes()
    check({k:v['sha256']for k,v in original.items()}==EXPECTED and
          meta['image_sources']==original,'original image identity')
    check(meta['profile']==profile and meta['size']==p.stat().st_size,'carrier')
    check(meta['base_profile'] in ('os400','osmemory'),'RAM devices')
    report=dict(ramfs=digest(p),image_sources=original,devices=meta['devices'],
                entry=meta['init_sha256'],base=meta['base_profile'],programs={},
                desktop=digest(P/'out'/('qemu-r5-v5' if profile=='v5' else 'qemu-r5-link' if profile in ENDPOINT else 'qemu-r5-ports')),omitted_usb_power_modules=[],
                stock_files=0,stock_links=0,stock_elf=0,inodes={},scripts={})
    check(report['ramfs']==meta['sha256'],'carrier digest')
    pending=dict(meta['devices'],init=meta['init_sha256'])
    images=set(IMAGES)
    expected=BOARDS-{'fstab','fstab.ext'} if profile in FSTAB else BOARDS
    check({k.split('/')[-1] for k in pending if k.startswith('nmnt/board/')}==expected,'adapters')
    if profile in FSTAB:
        from .ram import sizes,header,MOUNT_SHA
        report['factory_fstab']=MOUNT_SHA
        report['scratch']=sizes()
        for index,length in report['scratch'].items():
            check(pending[f'nmnt/scratch/{index}.fat']==sha(header(index,length)),'guest FAT')
    with p.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as buf:
        for name,mode,uid,gid,pos,length in newc(buf):
            check(not name.startswith('/') and '..' not in PurePosixPath(name).parts and
                name.split('/')[0] in ('.','dev','bin','lib','init','proc','sys','nmnt','images','stage'),
                name+' guest carrier')
            with memoryview(buf)[pos:pos+length] as data:
                if name.startswith('images/'):
                    tag=name[7:]
                    check(tag in images and (mode,uid,gid)==(stat.S_IFREG|0o444,0,0) and
                          length==original[tag]['size'] and sha(data)==EXPECTED[tag],name+' volume')
                    images.remove(tag)
                    if tag in ('root','boot','apps'):ext(tag,data,report)
                elif stat.S_ISREG(mode):
                    check(sha(data)==pending.pop(name),name+' device')
                    if name=='init':check(data==p.with_suffix('.init').read_bytes(),'entry')
                    if name.startswith('nmnt/board/'):
                        check(data==(p.with_suffix('.board')/PurePosixPath(name).name).read_bytes(),name)
    check(not images and not pending,'carrier incomplete')
    check((report['stock_files'],report['stock_elf'],report['stock_links'],
           len(report['programs']))==(969,567,156,9),'original binaries')
    check(report['scripts']['boot']==report['scripts']['root'],'initrd scripts')
    for key,name in [('kernel','vmlinux.bin'),('av_camera','av-cam.bin')]:
        value=report[key]=digest(FW/'fs/nflasha3'/name)
        check(value+'  fs/nflasha3/'+name in (FW/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines(),key)
    return report
