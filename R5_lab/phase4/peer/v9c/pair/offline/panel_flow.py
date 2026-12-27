"""Per-boot display observations. Never infer a pixel read from a port arm."""
import re
from collections import Counter

def measure(cp, log):
    acks=Counter()
    rc={}
    ports={}
    arms=[]
    ready=Counter()
    lut=Counter()
    ctrl=[]
    samples={}
    panel={}
    for row in cp:
        if len(row)<6:continue
        ms,_,tcb,op,pc,va=row[:6]
        if op=='block' and pc in ('512248','5122f0','4b2168','49f99a'):
            rc[pc]=int(va)
        if len(row)<7:continue
        raw=row[6]
        if op=='intack' and va=='f13a200c':
            irq=int(raw,16)&1023
            if irq in (66,67,68,69,160):acks[str(irq)]+=1
        if op=='ready_src':ready[' '.join([raw]+row[9:])]+=1
        if op=='pig_R' and pc=='6b58c8' and va in ('11d3170','11c56f0'):
            if panel.get(va)!=raw:ctrl.append([int(ms),va,raw])
            panel[va]=raw
        if op=='W' and va in ('f1250034','f125003c','f1250060'):
            samples.setdefault(va,[]).append([int(ms),pc,raw])
        if op!='image_W':continue
        a=int(va,16)-0xf42a0000
        if 0x7400<=a<=0x7460 or 0x7480<=a<=0x74e0 or 0x7c00<=a<=0x7c60:
            lut[f'{a&~127:x}']+=1
        if not (0x1200<=a<0x1600 or 0x4200<=a<0x4600):continue
        k=f'{a&~127:x}'
        ports.setdefault(k,{})[f'{a&127:x}']=raw
        if not a&127 and int(raw,16)&1:
            arms.append([int(ms),tcb,pc,k,ports[k].copy()])
    packets=[dict(re.findall(r'([a-z_]+)=(\w+)',s))for s in log.splitlines()
              if s.startswith('R5CP9 DSI packet=')]
    return dict(dsi_samples=samples,dsi_packets_logged=len(packets),
        dcs_power=[[p['packet'],p['op'],p['awake'],p['on'],p['time']]for p in packets
                   if p['dt']=='5' and p['op'] in ('10','11','28','29')],
        vph_lut_writes=lut,devices=ctrl[:100],port_config_last_observed=ports,
        arms_observed=len(arms),sample_arms=arms[:8],irq_ack=acks,ready_sources=ready,
        block_totals_ge50=rc,visible_scene='unverified')
