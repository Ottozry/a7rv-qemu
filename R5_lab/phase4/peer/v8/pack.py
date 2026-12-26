"""Append only the v8 board device archive, preserving the verified carrier."""
import sys,stat,hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P.parents[1]/'rootfs'))
from build import encode,Item,verify


def pack():
    files={k:Item(stat.S_IFDIR|0o755) for k in ('.','nmnt','nmnt/board')}
    meta=json.loads((P/'build/v5.json').read_bytes())
    def put(name,data,mode=0o444):
        files['nmnt/'+name]=Item(stat.S_IFREG|mode,data)
    for name in ('insmod_drv2','setup_console'):
        buf=(P/'build/v5.board'/name).read_bytes()
        if hashlib.sha256(buf).hexdigest()!=meta['devices']['nmnt/board/'+name]:
            raise ValueError('v5 adapter changed')
        if name=='insmod_drv2':
            # The v8 board has 32 MiB reserved for the checked media and
            # playback extents. Preserve the boot-time command line guard.
            anchor=b'memrsv=0x00100000@0x41e000000:uc'
            if buf.count(anchor)!=1:raise ValueError('media pool guard')
            buf=buf.replace(anchor,b'memrsv=0x02000000@0x41e000000:uc')
            # No physical removable controller on this board. Its RM endpoint
            # would otherwise take the virtual device's subscription.
            for driver in ('mcmn_drv','ms_drv','mmc_drv'):
                entry=b'|/usr/kmod/'+driver.encode('ascii')+b'.ko'
                assert buf.count(entry)==1
                buf=buf.replace(entry,b'')
            marker=b'echo R5_BOOTIN_BEGIN'
            assert buf.count(marker)==1
            buf=buf.replace(marker,b'''/nmnt/sd8 || fail sd8_init
export LD_PRELOAD=/nmnt/card8.so
'''+marker)
        else:buf=b'unset LD_PRELOAD\n'+buf
        put('board/'+name,buf)
    put('sd8',(P/'out/sd8').read_bytes(),0o755)
    put('card8.so',(P/'out/card8.so').read_bytes(),0o755)
    data=encode(files)
    verify(data,files)
    (P/'out/sd8.cpio').write_bytes(data)
    print('sd8.cpio',len(data),hashlib.sha256(data).hexdigest())
if __name__=='__main__':pack()
