"""Read only the independently verified PCI window from the 7RM5 4.00 board."""
import hashlib
import re
import struct

def layer(packet):
    if len(packet)!=0x140000:raise ValueError('incomplete PCI transfer')
    header=struct.unpack_from('<5I',packet)
    if header[0] not in (0,0x10000) or header[1:]!=(0x80,0x100,0x96000,0x96100):
        raise ValueError('unexpected OSD layer')
    return packet[header[2]:header[4]]

def sha(data):
    return hashlib.sha256(data).hexdigest()

LAYER=re.compile(r'LAYER n=(\d+) valid=1 serial=(\d+) last_draw=([01]) sha256=([a-f0-9]{64})$')
DMA=re.compile(r'PANEL_DMA n=(\d+) src=(43b9a8000|439c16000) fragmented=0 bytes=1310720 entries=1 result=0 match=1 published=1 sha256=([a-f0-9]{64})$')

def receipts(directory,g):
    """Pair each physical DMA result with its matching OSD layer digest."""
    rows=[]
    pending=None
    draws=set()
    for line in g.splitlines():
        if line.startswith('READBACK '):
            draws.add(line.split('sha256=')[-1])
        if line.startswith('PANEL_DMA '):
            m=DMA.fullmatch(line)
            if pending or not m or int(m[1])!=len(rows)+1:
                raise ValueError('panel DMA ordering, layout or write failed')
            pending=m
        if line.startswith('LAYER '):
            m=LAYER.fullmatch(line)
            if not pending or not m or m[1]!=pending[1]:
                raise ValueError('missing PCI receipt')
            rows.append(dict(n=int(m[1]),serial=int(m[2]),source=pending[2],
                             payload=pending[3],frame=m[4],seen=m[4] in draws,current=m[3]=='1'))
            pending=None
    if not rows or pending:raise ValueError('incomplete frame log')
    data=(directory/'frames/panel.r5').read_bytes()
    if (sha(data)!=rows[-1]['payload'] or sha(layer(data))!=rows[-1]['frame']
            or struct.unpack_from('<I',data,32)[0]!=rows[-1]['serial']):
        raise ValueError('PCI bytes differ from DMA receipt')
    return rows
