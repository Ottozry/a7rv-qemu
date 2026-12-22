"""Assemble a disposable *carrier* for whole, unmodified filesystem images.
No mount, chroot, loop configuration or firmware execution occurs on the host.
"""
import hashlib, json, mmap, stat, sys
from pathlib import Path
D=Path(__file__).resolve().parent
P=D.parent
sys.path[:0]=[str(P.parents[1]/'rootfs'),str(P)]
from build import Item,encode,verify
import stock
from stock import check,digest,FW,newc

IMAGES={'boot':'fs/nflasha3/initrd.img'}
for tag,no in [('root',7),('apps',15),('sys',3),('cp',8)]:
    IMAGES[tag]=f'tar/0700_part_image/dev/nflasha{no}'
def hashes():
    sums={s[66:]:s[:64] for s in (FW/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()}
    manifest='fs/nflasha3_manifest.json'
    check(digest(FW/manifest)==sums[manifest],'initrd manifest')
    init,=[v for v in json.loads((FW/manifest).read_bytes())['entries_meta']if v['path']=='/initrd.img']
    sums[IMAGES['boot']]=init['sha256']
    expected={}
    for name,rel in IMAGES.items():
        p=FW/rel
        check(digest(p)==sums[rel],name+' firmware bytes')
        expected[name]=dict(relative=rel,size=p.stat().st_size,sha256=sums[rel])
    return expected

def ramfiles(base):
    source=P/'build'/(base+'.cpio')
    inputs=stock.audit(base)
    files={}
    with source.open('rb')as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)as b:
        for name,mode,uid,gid,o,z in newc(b):
            k=name.split('/')[0]
            if k in ('.','lib','bin','dev','proc','sys'):
                key=name
            elif k in ('lens','setting','tmp','log','cert'):key='nmnt/ram/'+name
            elif k=='simulation':
                if name.startswith('simulation/board/') and Path(name).name in ('setup_nflash','setup_rootfs'):
                    continue
                key='nmnt'+name[len(k):]
            else:continue
            if key in files:raise ValueError(name)
            files[key]=Item(mode,b[o:o+z],uid,gid)
    files['dev/console']=Item(stat.S_IFCHR|0o600,major=5,minor=1)
    files['dev/null']=Item(stat.S_IFCHR|0o666,major=1,minor=3)
    for directory in ['stage','images','nmnt/first','nmnt/ram']:
        files[directory]=Item(stat.S_IFDIR|0o755)
    for tag in ['attach','volume','hal-stock','hci-check','bus','lens','power']:
        real='power-memory' if tag=='power' and base=='osmemory' else tag
        files['nmnt/'+tag]=Item(stat.S_IFREG|0o755,(P/'out'/'mounts'/real).read_bytes())
    return files,inputs

def configure(files):
    files['init']=Item(stat.S_IFREG|0o755,(D/'init.sh').read_bytes())
    for name in ('insmod_drv1','insmod_drv2','setup_console','fstab','fstab.ext'):
        path='nmnt/board/'+name
        text=files[path].data.decode('ascii').replace('/simulation/','/nmnt/')
        if name=='insmod_drv1':
            text=text.replace('/nmnt/sony/insmod_drv1','/nmnt/first/insmod_drv1')
            text+='\n'+(D/'after-mount.sh').read_text('ascii')
        if name=='insmod_drv2':
            text=text.replace('busybox mkdir -p /data/misc/bluedroid /data/misc/bluetooth /persist/bluetooth /etc/bluetooth',
                              'busybox mkdir -p /etc/bluetooth')
            text=text.replace('echo R5_IN_MEMORY_VOLUMES',r'''echo R5_IN_MEMORY_VOLUMES
busybox grep -q ' / ext2 ro,' /proc/mounts || fail wrong_root
busybox grep -q ' /usr ext2 ro,' /proc/mounts || fail wrong_apps
busybox grep -q ' /cp vfat ro,' /proc/mounts || fail wrong_cp
busybox grep -q ' /system vfat ro,' /proc/mounts || fail wrong_system
echo R5_PIVOT_OK''')
        if name=='fstab':text=(D/'fstab').read_text('ascii')
        files[path]=Item(stat.S_IFREG|0o444,text.encode('ascii'))
    return files

def build(name,base):
    import peer_profiles as profiles
    check(name in profiles.BLOCKS and base in ('os400','osmemory'),name)
    if name in profiles.FIRMWARE+profiles.RUNTIME+profiles.STOCK_BUS:
        check((name in profiles.RECALL.values())==(base=='osmemory'),'mismatched APS-C recall policy')
    out=P/'build'
    check(name=='v5' or not (out/(name+'.cpio')).exists(),'preserve earlier boots, build a new profile')
    origins=hashes()
    files,inputs=ramfiles(base)
    configure(files)
    if name in profiles.FSTAB:
        from media.ram import configure as virtual_disks
        virtual_disks(files)
    if name in profiles.ENDPOINT:
        from media.bus import configure as wire
        wire(files,base,name in profiles.DIRECT_LINK)
    if name=='v5':
        for tag in ('body','power'):
            files['nmnt/'+tag]=Item(stat.S_IFREG|0o755,(P/'out/mounts'/(tag+'-v5')).read_bytes())
        k='nmnt/board/insmod_drv2'
        script=files[k].data.replace(b'load_module "$1" Backup_load=1 Backup_save=0',
            b'/nmnt/body load || fail "v5_load_$?"\n            load_module "$1" Backup_load=1 Backup_save=1')
        script=script.replace(b'echo R5_BOOTIN_BEGIN',b'( /nmnt/body serve ; echo "R5_BODY_EXIT rc=$?" ) &\necho R5_BOOTIN_BEGIN')
        check(b'Backup_save=1' in script and b'/nmnt/body serve' in script,'v5 start')
        files[k]=Item(stat.S_IFREG|0o444,script)
    extra={k:hashlib.sha256(f.data).hexdigest() for k,f in files.items()
           if stat.S_ISREG(f.mode) and k!='init'}
    for tag,im in origins.items():
        blob=(FW/im['relative']).read_bytes()
        check(hashlib.sha256(blob).hexdigest()==im['sha256'],im['relative'])
        files['images/'+tag]=Item(stat.S_IFREG|0o444,blob)
    raw=encode(files)
    verify(raw,files)
    check(0<len(raw)<0x28000000,'initramfs bounds')
    info=dict(profile=name,sha256=hashlib.sha256(raw).hexdigest(),size=len(raw),
              init_sha256=hashlib.sha256(files['init'].data).hexdigest(),devices=extra,
              image_sources=origins,base_profile=base,base_archive=inputs['ramfs'])
    sub=out/(name+'.board')
    sub.mkdir(exist_ok=True)
    for path,it in files.items():
        if path.startswith('nmnt/board/'):(sub/Path(path).name).write_bytes(it.data)
    (out/(name+'.init')).write_bytes(files['init'].data)
    (out/(name+'.cpio')).write_bytes(raw)
    (out/(name+'.json')).write_text(json.dumps(info,indent=2)+'\n',encoding='utf8')
    print(name,info['size'],info['sha256'])
if __name__=='__main__':
    build(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else 'os400')
