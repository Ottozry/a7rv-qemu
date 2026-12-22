"""Prove that a stock endpoint driver really completed the two-way transfers.
Only inspect archived VM traces. Do not accept local guest RPC substitutes.
"""
import collections
import re
import struct
from stock import HERE,FW,check,digest
from verify import lines
from peer_profiles import DIRECT_LINK

def ordered(stream,parts,context):
    pos=0
    for part in parts:
        k=stream.find(part,pos)
        check(k>=pos,context+' '+part)
        pos=k+len(part)

def row(g,pattern):
    match,=re.findall('^'+pattern+'$',g,re.M)
    return tuple(map(int,match))

def report(n,g):
    got,modeled,other,replies,nack,bells,lo,hi,shown,stopped=row(g,
        r'LINK_SUM accepted=(\d+) handled=(\d+) unmodeled=(\d+) done=(\d+) negative=(\d+) bells=(\d+) irq=(\d+)/(\d+) presents=(\d+) stopped=(\d+)')
    check(got==modeled+other and got>=modeled>=replies>0 and not nack and not stopped,n+' ownership')
    lanes=[tuple(map(int,m))for m in re.findall(
        r'^LINK_LANE lane=(\d+) accepted=(\d+) released=(\d+) replies=(\d+) retired=(\d+) pending=(\d+)$',g,re.M)]
    check([s[0]for s in lanes]==list(range(4)) and all(k==a and r==b and not p for _,k,a,r,b,p in lanes)
          and sum(s[1]for s in lanes)==got and sum(s[3]for s in lanes)==replies and
          0<lo<=got and lo+hi<=bells,n+' four rings')
    check(shown==g.count('PANEL_DMA n=')==g.count('LAYER n=') and shown>=2,n+' presentation count')
    result=dict(accepted=got,handled=modeled,other=other,replies=replies,rejected=nack,
                pins=bells,low_irq=lo,high_irq=hi,shown=shown,lanes=lanes)
    if n in ('origbus','joined'):return result
    w,r,read4,w5,errors=row(g,r'LINK_DMA_SUM w0=(\d+) r0=(\d+) r4=(\d+) w5=(\d+) fault=(\d+)')
    check(not errors and w==got+replies and r==replies and read4==1 and w5==shown,n+' DMA ledger')
    count,overflow=row(g,r'LINK_DISTRIBUTION groups=(\d+) overflow=(\d+)')
    classes=re.findall(r'^LINK_CLASS dst=(\w+) src=(\w+) first=(\w+) n=(\d+) action=(\d+) hits=(\d+) bytes=(\d+)$',g,re.M)
    stats=collections.Counter()
    detail=[]
    for dst,src,op,length,state,hits,total in classes:
        a,h,z,b=map(int,(state,hits,length,total))
        check(a in range(5) and h>0 and h*z==b,n+' class')
        stats[a]+=h
        detail.append(dict(dst=dst,src=src,op=op,size=z,action=a,count=h,bytes=b))
    check(count==len(detail) and not overflow and stats[1]+stats[2]==modeled and
          stats[2]==replies and sum(stats.values())==got,n+' traffic ledger')
    def total(dst,opcode,size,a):
        return sum(c['count']for c in detail if (c['dst'],c['op'],c['size'],c['action'])==(dst,opcode,size,a))
    check(total('9281074e','2002',8,1)==shown and total('9281074e','2001',8,2)==shown and
          total('9061003c','2a',40,2)==shown,n+' LIRO requests and returns')
    result.update(dma=dict(send0=w,read0=r,read4=read4,send5=w5,errors=errors),traffic=detail,
                  command4=total('912503d0','4',8,2))
    return result

def device(d,j,t,tree):
    from pcie.check import REGS,COPY,MATCH,COUNT,CLOCK,DT,PEER_SHA
    n=d.name
    g=lines(d/'gpe.log')
    profile=j['peer_profile']
    args=j['command']
    board=HERE/'build'/(profile+'.board')/'insmod_drv2'
    check(digest(board)==j['build']['devices']['nmnt/board/insmod_drv2'] and
          'Backup_load=1 Backup_save=0' in lines(board) and
          not any(k.endswith('.ko') for k in j['build']['devices']),n+' no external guest module')
    check('initcall_blacklist' not in args[args.index('-append')+1] and
          'sony_virtual_cp_transport' not in t and 'R5_BUSINESS ' not in t and
          'R5_ROM_STATUS ' not in t and 'R5_LIRO_OSD ' not in t,n+' original transport')
    if profile in DIRECT_LINK:
        check('nmnt/bus' not in j['build']['devices'] and 'R5_BUS_EXIT' not in t,n+' no MPR helper')
    ordered(t,['R5_LINK_ROM length=1393525 domain=pci writable=0 persistent=0','[1556:1100] type 00',
               'pci 0000:01:00.0: BAR 0: assigned [mem 0xe0000000-0xe0ffffff]',
               'pci_ep_cp_probe','pci_ep_cp 0000:01:00.0: enabling device',
               'R5_MODULE_RESULT /usr/kmod/pci_ep_cp.ko rc=0','R5_PCI_AFFINITY after=4',
               'R5_MODULE_RESULT /usr/kmod/pcie-if.ko rc=0','R5_BUS_AFFINITY irq=91 mask=4',
               'R5_BUS_AFFINITY irq=92 mask=4','pcie_ep_int_hi','pcie_ep_int_lo','pcie_if 45056 '],n)
    check('R5_LINK_IRQ enabled=ff target=4' in t and
          re.search(r'R5_BUS_IRQ (pre|final)\s+92:\s+0\s+0\s+[1-9]\d*\s+0\s+GIC-0\s+92 Edge\s+pcie_ep_int_lo',t),n+' IRQ')
    check(all(tag not in g for tag in ('LINK_ERROR ','LINK_MISMATCH ','LINK_DATA_RANGE ')),n+' device error')
    ordered(g,['LINK_START base=403f80000 size=80000 id=11001556','LINK_PIN n=1 ',
               'LINK_IRQ number=92 enabled=ff target=4 edge=1'],n)
    first=re.search(r'^LINK_PACKET n=(\d+) lane=0 dst=912503d0 src=(811d6[0-9a-f]{3}) len=8 first=4 sync=0$',g,re.M)
    check(first,n+' command 4')
    dynamic=first[2]
    ordered(g,[first[0],f'LINK_SERVICE n={first[1]} lane=0 dst=912503d0 src={dynamic} op=4 sent=8 reply=8',
               'dst='+dynamic+' src=912503d0 rc=0',' op=0 sent=20 reply=20',' op=1 sent=12 reply=12'],n+' command 4')
    for tag in ('op=3007 sent=24 reply=24 ready=1','op=146 sent=10 reply=12 ready=1'):
        check(tag in g,n+' service '+tag)
    check(re.findall(r'LINK_SNAPSHOT phase=(\d) ticket=(\w+) status=(-?\d+)',g)==
          [('3','72560000','0'),('0','72560003','0')] and
          g.count(' op=30 sent=40 reply=40 ready=1 ')==2,n+' lease')
    ops=[(int(a,16),int(b,16))for a,b in re.findall(r'R5_EDMA off=(\w+) val=(\w+) rc=0 irq=[01]',t)]
    k=ops.index((0xb08,COUNT))
    check(ops[k:k+7]==REGS and ops.count((0x30,4))==1 and (0x10,0) in ops and
          t.count(COPY)==t.count(MATCH)==1,n+' EDMA')
    ordered(t,['R5_EDMA off=30 val=4 rc=0 irq=1',COPY,MATCH,'R5_EDMA off=ac val=100010 rc=0 irq=0'],n+' snapshot')
    check(j['counter_hz']==CLOCK and j['timer_source']==digest(FW/DT)
          and args[args.index('-cpu')+1]=='cortex-a35,cntfrq=2000000'
          and tree['/timer']['clock-frequency']==struct.pack('>I',CLOCK) and
          'timer(s) running at 2.00MHz' in t,n+' native counter')
    bus=report(n,g)
    return dict(counter_hz=CLOCK,stalls=t.count('PCIe:STALL:'),device_readback=PEER_SHA,bytes=COUNT,
          acquire=0,release=0,first_reply_queue=dynamic,bus=bus,
          background_reply=' op=3006 sent=24 reply=24 ready=1' in g,
          unmapped_pcie_n='ERROR:pcie_root_ctrl:ch=4' in t,
          bridge_io_unassigned='BAR 7: failed to assign' in t)

def display(d,j,t,g):
    check(j['build']['devices']['nmnt/lens']==digest(HERE/'out/mounts/lens-link') and
          'R5_LENS_READY trigger=liro' in t,d.name+' optical state')
    ordered(g,['dst=9281074e src=82806','op=2001 sent=8 reply=32','dst=9061003c src=82826',
          'op=2a sent=40 reply=40','PANEL_DMA n=1 ','LAYER n=1 valid=1',
          'dst=9281074e src=8280074d op=2002 sent=8 reply=0 ready=1 presents=1'],d.name+' display')

def aggregate(sessions):
    """Reconcile all the bus experiments separately from historical probes."""
    buses=[s['checks']['bus'] for s in sessions.values()]
    count=lambda k:sum(r[k] for r in buses)
    dma={k:sum(r['dma'][k] for r in buses) for k in ('send0','read0','read4','send5','errors')}
    groups=collections.Counter()
    actions=collections.Counter()
    for r in buses:
        for group in r['traffic']:
            actions[group['action']]+=group['count']
            if group['action']==0:groups[group['dst']]+=group['count']
    check(all(r['command4']>=1 and r['replies']>0 for r in buses),'missing business replies')
    check(all(s['modules']==s['launch']['loaded']==32 and s['launch']['stock_pivot'] and
              s['launch']['attachments']==5 and s['cpus']==4 and not s['controllers']['blacklisted']
              for s in sessions.values()),'complete stock boot')
    check(len(buses)==dma['read4'] and count('replies')==dma['read0']==actions[2]
          and dma['send5']==count('shown') and not dma['errors'],'DMA totals')
    return dict(accepted=count('accepted'),modeled=count('handled'),no_business_model=count('other'),
          command4=count('command4'),replies=count('replies'),rejected=count('rejected'),
          pending=sum(lane[5]for r in buses for lane in r['lanes']),dma=dma,
          modeled_one_way=actions[1],transport_only=actions[0],unsupported_sync=actions[3],
          oversized=actions[4],transport_only_queue_counts=dict(groups.most_common()),
          unassigned_bridge_io=sum(s['checks']['bridge_io_unassigned'] for s in sessions.values()),
          null_translation_logs=sum(s['null_translation_logs'] for s in sessions.values()))
