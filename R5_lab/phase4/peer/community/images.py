"""Explicitly selected, fixed, local experimental images. Never used for the user body."""
import json,re
from pathlib import Path
AP='bec8e7d213be68113b51ebf79af869a8839ade31e886aa13671261d0ffb07c2d'
V5='5eeab473ef2aa9270034006a4e3d1fdbcf85d515ffb0a567529ebb34e20c9092'
def select(folder,instance):
    if not re.fullmatch('ha483_[a-z0-9_]{1,18}',instance):raise ValueError('experimental body required')
    ap=AP
    if instance=='ha483_qa1':
        archive=folder/'result/ha483.cpio'
        sha='78dc2a2063063a7ccaa9397c4e7434c33bc8c18273d637e926802ed32e009dfb'
    elif instance.startswith('ha483_fix'):
        archive=folder/'split/ha483ui.cpio'
        sha='b4ee85606417e3c7d2c7549539c84d9b66114679b8797b594d388ec2d7cf6dda'
        ap='ed01a7f330d939ab8f7956a46fab7be321674a8a391c1e45b01eb88940e15d03'
    else:
        archive=folder/'result/ha483ui.cpio'
        sha='ff0c3c693a955ee42ea4548ca7ff5d6932861891aa042c61458eb09848ab5105'
    info=json.loads(archive.with_suffix('.json').read_bytes())
    if (info['sha256'],info['ap'],info['base'])!=(sha,ap,V5):raise ValueError('unrecognized experimental build')
    return archive,info
