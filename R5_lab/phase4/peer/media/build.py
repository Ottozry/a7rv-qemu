"""Compile standalone board helpers for /nmnt, an empty mountpoint
already present in the unmodified temporary and production roots.
Only lab sources are compiled; vendor applications are not relinked.
"""
from pathlib import Path
import hashlib,subprocess as sp
P=Path(__file__).resolve().parent
SRC=P.parent
DEST=SRC/'out'/'mounts'
LIB=SRC.parents[2]/'固件解包_A7R5_4.00/fs/nflasha7/lib'
flags='-std=gnu11 -Wall -Wextra -Werror -O2 -fPIE -pie -nostdlib -fno-stack-protector -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 -Wl,-e,_start -Wl,--as-needed -Wl,-z,relro,-z,now'
def helper(dest,source,*defs):
    p=SRC/source
    code=p.read_text('utf8')
    if source!='media/attach.c' and '/simulation/' not in code:raise ValueError(dest)
    code=code.replace('/simulation/','/nmnt/').replace('#include "ancestry.h"','#include "media-parent.h"')
    out=DEST/dest
    cmd=['aarch64-linux-gnu-gcc',*flags.split(),*('-D'+v for v in defs),
         '-iquote',str(P),'-iquote',str(p.parent),'-x','c','-','-x','none',
         *(str(LIB/k)for k in ('libdl-2.25.so','libc-2.25.so','ld-2.25.so')),'-lgcc','-o',str(out)]
    sp.run(cmd,check=True,input=code.encode())
    print(dest,hashlib.sha256(out.read_bytes()).hexdigest()[:12])
if __name__=='__main__':
    DEST.mkdir(exist_ok=True)
    import sys
    if sys.argv[1:]==['--v5']:
        helper('power-v5','power.c','R5_ORIGINAL_INIT','R5_BOARD_BUTTONS','R5_SCREEN','R5_DIAL','R5_PCIE_PEER','R5_KEEP')
        helper('body-v5','body.c')
        raise SystemExit(0)
    if sys.argv[1:]==['--scratch']:
        helper('attach-scratch','media/attach.c','R5_GUEST_SCRATCH')
        raise SystemExit(0)
    if sys.argv[1:]==['--link']:
        args='R5_ORIGINAL_INIT R5_BOARD_BUTTONS R5_SCREEN R5_DIAL R5_PCIE_PEER'.split()
        helper('power-link','power.c',*args)
        helper('power-link-memory','power.c',*args,'R5_RECALL')
        helper('bus-link','local.c','R5_PCIE_PEER')
        helper('lens-link','local.c','R5_OSD','R5_AREA','R5_AREA_ONLY','R5_FULL','R5_PCIE_PEER')
        raise SystemExit(0)
    if sys.argv[1:]:raise ValueError('expected --link, --scratch or no options')
    helper('attach','media/attach.c')
    helper('volume','volume.c','R5_ORIGINAL_INIT')
    helper('hal-stock','../bt/hal-stock.c')
    helper('hci-check','../bt/hci-check.c')
    helper('bus','local.c')
    helper('lens','local.c','R5_OSD','R5_AREA','R5_AREA_ONLY')
    args='R5_ORIGINAL_INIT R5_BOARD_BUTTONS R5_SCREEN R5_DIAL'.split()
    helper('power','power.c',*args)
    helper('power-memory','power.c',*args,'R5_RECALL')
