"""Build a transient test guest with original Linux application service drivers."""
import json,stat,sys
from pathlib import Path
import build,build_app
from build import Item,BASE,FS,OUT,digest,check
fw=FS.parent
def guest_files(mode='services'):
    target=mode
    if mode in ('mounted','property'): mode='menu'
    files={**build.original(),**build_app.application(),**build.probe()}
    for nm in ['DmmCfg.bin','ulogio.bin','facedmy.bin','kemco.txt','cxd90057.dtb']:
        f=fw/'tar/0800_appli/setting'/nm
        data=f.read_bytes()
        check((digest(data)+'  '+f.relative_to(fw).as_posix()) in (fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines(),nm)
        files['setting/'+nm]=Item(stat.S_IFREG|0o644,data)
    stage=files['init'].data[:-5].replace(b'-o ro -t proc',b'-t proc')
    guest='camera' if mode in ('headless','dual','ui','menu') else mode
    script=(BASE/(guest+'.sh')).read_text(encoding='ascii').strip().encode('ascii')
    if mode in ('headless','dual','ui','menu'):
        # The isolated board has no physical USB power/port controllers.
        for module in ('usbg_buspower','usb_beets','usb_buspwr'):
            del files['usr/kmod/'+module+'.ko']
    if mode in ('ui','menu'):del files['usr/kmod/usb_current.ko']
    if mode in ('dual','ui'):
        script=script.replace(b'echo 0 > "$d/cpuset.cpus"',b'echo 0-1 > "$d/cpuset.cpus"')
        script=script.replace(b'    /usr/bin/bootin.elf &',b'    LD_DEBUG=files /usr/bin/bootin.elf &')
    if mode=='menu':
        # On a four-core board use Sony's own group setup.
        script=script.split(b'# Software simulation')[0]+b'INITRC_DIR=/sbin/initrc\n. /sbin/initrc/setup_shielding\n'+script[script.index(b'echo R5_SERVICES'):]
        script=script.split(b'for delay in')[0]+(BASE/'observe.sh').read_bytes().replace(b'\r\n',b'\n')
    if mode in ('init','camera','headless','dual','ui','menu'):
        # Only the out-of-box region file named by the Sony update manifest.
        p=fw/'tar/0110_backup'
        f=p.joinpath(*(p/'MainDest.txt').read_text(encoding='ascii').splitlines())
        check(f==p/'SYSIPSX-DSLR/GL/CX89200_UC2.bin','unexpected default profile')
        profile=f.read_bytes()
        check((digest(profile)+'  '+f.relative_to(fw).as_posix()) in (fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines(),f.name)
        files['setting/Backup.bin']=Item(stat.S_IFREG|0o600,profile)
        files['setting/Backup.bak']=Item(stat.S_IFREG|0o600,profile)
    if target in ('mounted','property'):
        receipts=set((fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines())
        def include(p,dest):
            data=p.read_bytes()
            check((digest(data)+'  '+p.relative_to(fw).as_posix()) in receipts,p.name)
            for parent in Path(dest).parents:
                files.setdefault(parent.as_posix(),Item(stat.S_IFDIR|0o755))
            files[dest]=Item(stat.S_IFREG|0o644,data)
        update=fw/'tar/0800_appli'
        for p in (update/'tmp/images').glob('*'):
            include(p,'tmp/images/'+p.name)
        for name in ['hosts','nsswitch.conf','protocols','services','toprc','config.spec']:
            include(update/'tmp'/name,'tmp/'+name)
        include(update/'lens/lensfile.bin','lens/lensfile.bin')
        for src,dst in [('nflasha8','cp'),('nflasha3','system')]:
            for p in (FS/src).rglob('*'):
                if p.is_file():include(p,dst+'/'+p.relative_to(FS/src).as_posix())
        mounts=(BASE/'mounts.sh').read_text(encoding='ascii').strip().encode('ascii')
        script=script.replace(b'busybox mkdir -p /tmp/images',mounts+b'\nbusybox mkdir -p /tmp/images')
        if target=='property':
            start=(BASE/'property.sh').read_text(encoding='ascii').strip().encode('ascii')
            script=script.replace(b'echo R5_BOOTIN_BEGIN',start+b'\necho R5_BOOTIN_BEGIN')
    mode=target
    files['init']=Item(stat.S_IFREG|0o755,stage+script+b'\n')
    return files

def assemble(mode='services'):
    files=guest_files(mode)
    raw=build.encode(files)
    build.verify(raw,files)
    path=OUT/(mode+'.cpio')
    path.write_bytes(raw)
    man={'mode':mode,'sha256':digest(raw),'size':len(raw),'count':len(files),'init_sha256':digest(files['init'].data)}
    path.with_suffix('.json').write_text(json.dumps(man,indent=2))
    print(man)
if __name__=='__main__':
    name=sys.argv[1] if len(sys.argv)>1 else 'services'
    check(name in ('services','init','camera','headless','dual','ui','menu','mounted','property'),name)
    assemble(name)
