"""Independent serial + full-frame + key-sequence checks. No graphics imports.
Only known, visually reviewed 640x480 menu screens are positive examples.
A miss on a different language or another menu is inconclusive.
"""
from pathlib import Path
import hashlib
import re

LANGUAGE='03a7afcbe431280be094fa0224d1bf1ab0e62cb0a5d8f7cd75730e973557b3c2'
HOME={
    '1b86e1fe5df61e08647dab88a76fc58da43bb7c446831d0e9783441eb39d37ab':'zh-Hant',
    'ecad558640f417093c868e5e4a34ae69b7f298d186e26de7e2d9d161c4d40ceb':'zh-Hant',
    'b59bd07a91b5360533d44c7febc1d0b9dde852463771a2b67eabefdbc275476d':'en',
    'f1c3d152beac207689bc43316e3ae16b5a0e48984fdad6ed4eb4e1ab41f21b71':'en',
    'eb50bc5dcc7084e84926d81bb46a0e7782678c0875f803ea3af832d1a8b35ca8':'zh-Hans',
    '24fd7b527d1c290a18f0a2b18cd5593bab52c3e0a693dc58ca60b87afeae7019':'zh-Hans',
    '89dc03c82b587cb5298b9678e85fd2cdf3e1ec83a2944732f1d91f568df86e7d':'zh-Hans',
    '25e562fb3f83da4f03fd606ff142d9e41bed274eb0f365b13a0cc4bb4af1e337':'zh-Hans',
    'f7b799e87e70c89ef178abddb2cd8f9398a9e2bd008c7b81f1b3d5d9e3d647dc':'zh-Hant',
    'eeddcdbc27b6620d8e0b5983efdf0115cca412a144a53f3c097b26a6a31b0b03':'zh-Hant',
    'a09185e73d7fa0af2507c7a965c4fd6a717e8d2255001504845f021e9a98ba8f':'en',
    '6fc6956244547b71e85bc634e3b62d42674dbac9e25986a0dd9f1a99111ac3a9':'en',
}
SHOOT={
    '65b06bbd951d003b1be6fbd0e6cdb7b4bbdf0d5fbcd124d1adda1efac0c4add0':'zh-Hans',
    'c3effc9fa9cd471463038dc384a873577afdec9244a6087d5f0204689feef014':'zh-Hans',
    'ef4df7f71654a97bb8e4d229669c1be87be8a65a1eed285514ca6d9d1f493776':'zh-Hans',
    '6b48e6ea63480fd9b8aabae1591866b46747350d7c4a30a5ea1edcefb5beff6e':'zh-Hant',
    'b48c788e49c9b6c447e926cb10d784ff3a53f05874d4e000df8624aa52207724':'en',
    'd4b3a74c881c51b6ba93654619e0839c40f10de8a50f6235675f3d536cb4955c':'zh-Hant',
    '41562c76c1eea412721f29ff2606d830c82db429cd49f8ebdf6a98d6317ccfe4':'en',
}
FRAME=re.compile(r'READBACK id=(\d+) draw=\d+ base=([0-9a-f]+) width=640 height=480 stride=640 sha256=([0-9a-f]{64})$')
KEY=re.compile(r'KEY_(DOWN|UP) n=(\d+) key=([euldrmpcxfiqv1-8]) ')
def signature(data):
    if len(data)!=640*480*2:raise ValueError('partial LCD readback')
    return hashlib.sha256(data).hexdigest()

def inspect(directory,serial,boot):
    d=Path(directory)
    g=(d/'gpe.log').read_text(errors='replace')
    ready=all(boot.get(k) for k in ('kernel','stock_user_space','bootin','im','graphics',
                                      'appfw_mapping','appfw_task')) and not boot['exception']
    pe=re.search(r'^PE committed=([1-9]\d*) syncs=([1-9]\d*) fault=0 ',g,re.M)
    remote='R5_LIRO_OSD ' in serial or 'LINK_START base=' in g
    receipts=[]
    if remote:
        import liro
        try:receipts=liro.receipts(d,g)
        except (OSError,ValueError):ready=False
    ready=bool(ready and pe and (bool(receipts) if remote else 'R5_OSD_SWAP' in serial) and 'scr7001_1003' in serial)
    down=[]
    up=[]
    scan=[]
    valid=True
    for line in g.splitlines():
        key=KEY.match(line)
        if key:
            direction,num,k=key.groups()
            if direction=='DOWN':
                valid &= len(up)==len(down) and int(num)==len(down)+1
                down.append(k)
            else:
                valid &= len(up)+1==int(num)==len(down) and down[-1]==k
                up.append(k)
        m=FRAME.match(line)
        if m:
            seq,base,sha=m.groups()
            valid &= int(seq)==len(scan)
            scan.append((sha,len(down),base))
    keys=''.join(up)
    valid &= (up==down)
    if (d/'keys.in').is_file():valid &= (d/'keys.in').read_bytes()==keys.encode()
    lang=next((i for i,(h,n,_) in enumerate(scan) if h==LANGUAGE and n==0),None)
    home=None
    shot=None
    for i,(sha,n,base) in enumerate(scan):
        if home is None and lang is not None and i>lang and sha in HOME and 'm' in keys[:n]:
            home=i
        if home is not None and i>home and SHOOT.get(sha)==HOME[scan[home][0]]:
            if re.search('l+d[dr]*r',keys[scan[home][1]:n]):
                shot=i
                break
    archived=list((d/'frames').glob('*.raw'))
    confirmed=0
    # draw.inc archives only the first 96 diagnostic frames. The SHA-256
    # stream continues. In desktop mode there is only a rolling preview.
    archive_ok=True
    if archived:
        for i,(sha,_,base) in enumerate(scan[:96]):
            f=d/'frames'/f'{i:03}-{base}.raw'
            if not f.is_file() or signature(f.read_bytes())!=sha:break
            confirmed+=1
        archive_ok=confirmed==len(archived)==min(96,len(scan))
    frame_ok=ready and archive_ok and home is not None
    if remote:
        delivered={row['frame'] for row in receipts}
        frame_ok=frame_ok and LANGUAGE in delivered and scan[home][0] in delivered
        if shot is not None and scan[shot][0] not in delivered:shot=None
    proof=dict(display_log_sha256=hashlib.sha256((d/'gpe.log').read_bytes()).hexdigest(),
               scanouts=len(scan),raw_archives_verified=confirmed,pressed=len(down),
               archive_ok=archive_ok if archived else None,
               released=len(up),keys_matched=bool(valid),language_frame=lang,home_frame=home,
               shooting_frame=shot,locale=HOME[scan[home][0]] if home is not None else None,
               pe_syncs=int(pe[2]) if pe else None)
    if remote:proof['dma_receipts']=len(receipts)
    return dict(menu_frame_verified=bool(frame_ok),menu_interaction_verified=bool(frame_ok and valid and shot is not None),
                display_proof=proof)
