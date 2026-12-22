"""Tiny FAT prefixes expanded to sparse, single-boot files by the ARM guest.

Only virtual RAM receives writes. No disk API is used by this generator.
Sizes, filesystem types and allocation units follow mount.conf in this package.
"""
from pathlib import Path
import stat,struct
from stock import FW,digest,check

DIR=Path(__file__).resolve().parent
MOUNT=FW/'tar/0100_config/mount.conf'
MOUNT_SHA='0ca833d35b80949f17585b37b8db1e35e767ea9f0dcd03c8c1ef747249750a30'
NODES={2:'/setting',10:'/tmp',11:'/log',12:'/cert',18:'/lens',22:'/usr/data/ai_dict/usr'}

def sizes():
    check(digest(MOUNT)==MOUNT_SHA,'stock scratch media configuration')
    lines=[l.split() for l in MOUNT.read_text('ascii').splitlines() if l.startswith('/dev/')]
    result={}
    for n,dir in NODES.items():
        row,=[r for r in lines if r[0]==f'/dev/nflasha{n}']
        check(row[1:3]==[dir,'vfat'] and row[4]=='16384',dir+' type')
        result[n]=int(row[3])
    return result

def header(no,length):
    # Sector 0, one FAT, 512 root directory entries. All subsequent bytes,
    # including the empty root directory, are implicit zero pages in RAM.
    sectors=length//512
    check(length==sectors*512 and 24576<=sectors<=614400,'FAT size')
    entries=512
    bits=12 if sectors//32<4085 else 16
    n_fat=1
    while True:
        clusters=(sectors-1-n_fat-entries//16)//32
        check(0<clusters<65525 and ((clusters<4085)==(bits==12)),'cluster count')
        if (clusters+2)*bits<=4096*n_fat:break
        n_fat+=1
    raw=bytearray(512*(1+n_fat))
    raw[:11]=b'\xeb\x3c\x90R5GUEST '
    short=sectors if sectors<65536 else 0
    struct.pack_into('<HBHBHHBHHHII',raw,11,512,32,1,1,entries,short,0xf8,n_fat,32,64,0,
                     0 if short else sectors)
    struct.pack_into('<BBBI11s8s',raw,36,0x80,0,0x29,0x04000000|no,
                     b'NO NAME    ',f'FAT{bits}   '.encode())
    raw[510:515]=b'\x55\xaa\xf8\xff\xff'
    if bits==16:raw[515]=0xff
    check(len(raw)==512*(1+n_fat) and len(raw)<=65536,'volume prefix')
    return bytes(raw)

def configure(files):
    from build import Item
    files['nmnt/scratch']=Item(stat.S_IFDIR|0o700)
    for n,length in sizes().items():
        files[f'nmnt/scratch/{n}.fat']=Item(stat.S_IFREG|0o600,header(n,length))
    def substitute(name,a,b):
        orig=files[name]
        check(orig.data.count(a)==1,name+' replacement')
        files[name]=Item(orig.mode,orig.data.replace(a,b))
    files['nmnt/attach']=Item(stat.S_IFREG|0o755,(DIR.parent/'out/mounts/attach-scratch').read_bytes())
    files['nmnt/seed.sh']=Item(stat.S_IFREG|0o444,(DIR/'seed.sh').read_bytes())
    substitute('init',b'busybox mount -t ext2',b'. /nmnt/seed.sh\nbusybox mount -t ext2')
    for name in ('fstab','fstab.ext'):
        del files['nmnt/board/'+name]
    # Keep all three mount tables in the factory images. Supplement them
    # with devpts and tmpfs for the local HCI service after init2 mount -a.
    substitute('nmnt/board/insmod_drv1',b'in fstab fstab.ext insmod_drv2',b'in insmod_drv2')
    substitute('nmnt/board/insmod_drv2',b'busybox cat /proc/mounts',b'''busybox mount -t devpts devpts /dev/pts || fail guest_pty
busybox mount -t tmpfs tmpfs /tmp_bt || fail guest_bt
busybox cat /proc/mounts''')
    checks=[f"busybox grep -q '^/dev/nflasha{n} {dir} vfat rw,' /proc/mounts || fail {n}_volume"
        for n,dir in [*NODES.items(),(10,'/var'),(10,'/etc')] if n!=22]
    checks+=['[ -s /setting/Backup.bin ] && [ -s /lens/lensfile.bin ] || fail settings_data',
        '[ -s /tmp/images/Sony_DI_Icons.ttf ] && [ -s /etc/hosts ] || fail runtime_data',
        'echo R5_SONY_FSTAB_OK','echo R5_PIVOT_OK']
    substitute('nmnt/board/insmod_drv2',b'echo R5_PIVOT_OK','\n'.join(checks).encode('ascii'))
