"""Device tree for an AP and one volatile test endpoint, A7R V 4.00.

The DT properties are read from this camera's cxd90057.dtb. Link integration
follows the A7C II test-board notes retained under reference/ and ../display.
Use only on the separately compiled vlink test board.
"""
import struct
def cells(*v):return struct.pack('>'+str(len(v))+'I',*v)
def u64(v):return struct.pack('>Q',v)
def decode(v):return list(struct.unpack('>'+str(len(v)//4)+'I',v))

def io_map(t,stock,meta):
    """Use the original static I/O map on the isolated virt board.
    Only affects physical to virtual mappings in the guest. QEMU MMIO
    handlers still control their devices. Mapping is not emulation.
    """
    keys=['/iomem@0xf0000000','/iomem2@0xf0000000']
    spans=[(0xf0000000,0xe000000),(0xff000000,0x1000000)]
    for k,(p,n) in zip(keys,spans):
        expect=dict(device_type=b'iomap\0',phys=u64(p),virt=u64(0xffffffff00000000|p),
                    size=u64(n),memtype=cells(1))
        if stock[k]!=expect or k in t:raise ValueError(k)
    # Keep the virtual GIC aliases in the system block. The original
    # f0000000..fe000000 mapping overlaps them. Leave the GPIO, timer,
    # SCU, and the two GIC pages from boot/run.py untouched.
    old=[]
    spans=[(0xf0000000,0x101d000),(0xf103d000,0x5000),(0xf1046000,0x342000),
           (0xf138a000,0x17000),(0xf13a3000,0xfe000000-0xf13a3000)]
    occupied=[(0xf101d000,0x20000),(0xf1042000,0x4000),(0xf1388000,8192),
              (0xf13a1000,0x2000)]
    windows=sorted(spans+occupied)
    for (a,n),(b,_) in zip(windows,windows[1:]):
        if a+n>b or (a|b|n)&4095:raise ValueError('overlap')
    if any(not 0xf0000000<=p<p+n<=0xfe000000 for p,n in spans):raise ValueError('outside iomem')
    for name,node in list(t.items()):
        if node.get('device_type')!=b'iomap\0':continue
        p=int.from_bytes(node['phys'],'big')
        n=int.from_bytes(node['size'],'big')
        if not any(a<=p and p+n<=a+l for a,l in spans):continue
        if node['virt']!=u64(0xffffffff00000000|p) or node['memtype']!=cells(1):
            raise ValueError(name)
        old.append(name)
        del t[name]
    for p,n in spans:
        t[f'/r5-sys-{p:x}']=dict(stock[keys[0]],phys=u64(p),
                         virt=u64(0xffffffff00000000|p),size=u64(n))
    meta['static_maps']=dict(original=keys,replaced=old,windows=spans)

def extend(t,stock,meta):
    ctrl=t['/r5-ctrl-i']
    if ctrl['phys']!=u64(0xf7000000) or ctrl['size']!=u64(0x380000):raise ValueError('control')
    for name,start,length in [('wrap',0xf1100000,0x140000),('edma',0xf7380000,0x2000)]:
        t['/r5-'+name]={'device_type':b'iomap\0','phys':u64(start),'virt':u64(0xffffffff00000000|start),
                        'size':u64(length),'memtype':cells(1)}
        meta['io_windows'][name]=[start,length]
    def clean(src):
        return {k:v for k,v in stock[src].items() if k not in ('phandle','linux,phandle')}
    paths=['/soc/scu@F1388000','/soc/pcie_i']
    off=1+max(decode(p['phandle'])[0]for p in t.values()if 'phandle'in p)
    scu,clock,reset,intx=range(off,off+4)
    gic,=(p for p in t.values()if p.get('compatible')==b'arm,cortex-a15-gic\0')
    gicid=decode(gic['phandle'])[0]
    if gic['#address-cells']!=cells(2) or gic['#interrupt-cells']!=cells(3):raise ValueError('GIC')
    sys=clean(paths[0])
    if sys['reg']!=u64(0xf1388000)+u64(8192):raise ValueError('SCU')
    sys.update(compatible=b'syscon\0simple-mfd\0',phandle=cells(scu))
    t['/r5-syscon']=sys
    for child,h in [('/clock-controller@0',clock),('/rst@300',reset)]:
        node=clean(paths[0]+child)
        node.update(phandle=cells(h),syscon=cells(scu))
        t['/r5-syscon'+child]=node
    host=clean(paths[1])
    if host['compatible']!=b'snps,dw-pcie\0':raise ValueError('host')
    for field,h,old in [('clocks',clock,2),('resets',reset,3)]:
        codes=decode(host[field])
        if set(codes[::2])!={old} or len(codes)%2:raise ValueError(field)
        codes[::2]=[h]*(len(codes)//2)
        host[field]=cells(*codes)
    original=decode(host['interrupt-map'])
    if original[:8]!=[0,0,0,0,1,0,166,4] or len(original)!=32:raise ValueError('interrupts')
    mapping=[0,0,0,0,gicid,0,0,0,166,4]
    for i in range(4):
        if original[8+6*i:14+6*i]!=[0,0,0,i+1,5,i]:raise ValueError('INTx')
        mapping.extend([0,0,0,i+1,intx,i])
    ranges=decode(host['ranges'])
    if ranges!=[0x82000000,0,0xdffe0000,0,0xdffe0000,0,0x10000]:raise ValueError('PCI windows')
    ranges[-1]=0x2000000 # room for one aligned 16 MiB RAM BAR
    host.update(status=b'okay\0',ranges=cells(*ranges))
    host['interrupt-parent']=cells(gicid)
    host['interrupt-map']=cells(*mapping)
    t['/r5-pcie-i']=host
    irq=clean(paths[1]+'/interrupt-controller')
    irq['linux,phandle']=irq['phandle']=cells(intx)
    t['/r5-pcie-i/interrupt-controller']=irq
    t['/r5-pcie-i/pcie_i_bridge']=clean(paths[1]+'/pcie_i_bridge')
    # A single guest PCI domain. The generic host is still used inside QEMU
    # for its bus model. The camera sees its own DesignWare host only.
    ecam,=(p for p in t.values()if p.get('compatible')==b'pci-host-ecam-generic\0')
    ecam['status']=b'disabled\0'
    meta['pci_dma']=dict(controller=0,port=1,spi=166,volatile_bar_bytes=0x1000000,storage=False)
