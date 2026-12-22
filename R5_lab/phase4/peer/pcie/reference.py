"""Check local copies of the A7C II PCIe hardware model. Optional pinned download."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hashlib import sha256
import sys
import urllib.request

HERE=Path(__file__).resolve().parent
COMMIT='a372e5ad3b6826a33a1bd9604c45b3d173625217'
DEST=HERE.parent/'reference'/COMMIT/'pci'
BASE='https://raw.githubusercontent.com/chocotan/a7c2-qemu/'+COMMIT+'/'
MANIFEST=HERE.parents[2]/'reference/repo-manifest.txt'
SHA={line[66:]:line[:64] for line in MANIFEST.read_text().splitlines() if len(line)>66}
BASE_DIR='report/virtual-pcidma/hardware/'
HARDWARE="""sony_pcidma.c registers.c registers.h lli.c lli.h test_pcie_peer.c ccf.c ccf.h
            phy_sram.c phy_sram.h phy_clear_job.c phy_clear_job.h qemu_phy_init.c phy_calib.c phy_calib.h
            virt-pcidma.inc virt-pcie-peer.inc virt-pcie-scu.inc backup_peer.h""".split()
FILES=['LICENSE','report/virtual-pcidma/README.md','report/virtual-pcidma/build_candidate.py',
       'report/virtual-pcidma/iomap_board.py','report/virtual-pcidma/pcidma-client/client.c',
       'report/backup-transport.md','report/imaging-pixel-contract/PCIDMA-HARDWARE.md']
FILES.extend(BASE_DIR+name for name in HARDWARE)
ATU_DIR='report/virtual-atu/hardware/'
FILES.extend(ATU_DIR+name for name in ('atu_core.c','atu_core.h','sony_atu.c','virt-atu.inc'))

def path(file):
    if file not in FILES:raise ValueError('unlisted file')
    return DEST/(Path(file).name+'.txt')

def item(file):
    p=path(file)
    data=p.read_bytes()
    if sha256(data).hexdigest()!=SHA[file]:raise ValueError('pinned copy differs '+file)
    return data

def download(file):
    p=path(file)
    if not p.exists():
        with urllib.request.urlopen(BASE+file,timeout=35) as reply:
            src=reply.read(3*1024*1024)
        if sha256(src).hexdigest()!=SHA[file]:raise ValueError('upstream mismatch '+file)
        with p.open('xb') as f:f.write(src)
    return len(item(file))

if __name__=='__main__':
    if sys.argv[1:]==['--download']:
        DEST.mkdir(parents=True,exist_ok=True)
        with ThreadPoolExecutor(max_workers=4) as pool:print('bytes',sum(pool.map(download,FILES)))
    elif sys.argv[1:]:raise SystemExit('optional --download')
    for file in FILES:item(file)
    print('pinned',COMMIT,'validated',len(FILES))
