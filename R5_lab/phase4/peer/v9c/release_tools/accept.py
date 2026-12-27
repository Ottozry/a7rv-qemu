"""Stock dual-board milestone gate. One run, no emulation or legacy input."""
from pathlib import Path
from hashlib import sha256
import json,sys,argparse
from snapshot import prepare,read,record,ensure,save,digest,PROOF,V
from PIL import Image

def qualify(i,write=False):
    ident,out,run,r=prepare(i)
    p=PROOF
    files={
      'audit':p/'audit'/f'{ident}.json','system':p/'system'/ident/'system.json',
      'rpc':p/'system'/ident/'rpc.json','sensor':p/'sensor'/f'{ident}.json',
      'lcd':p/'frames'/f'{ident}-lcd.json','display':p/'display'/f'{ident}.json',
      'tour':p/'irq'/f'tour-{i}.json','exposure':p/'manual'/f'{i}-idt-exposure.json'}
    docs={k:read(v) for k,v in files.items()}
    audit=docs['audit']
    sysr,sen,lcd,disp,tour,exp=(docs[k]for k in ('system','sensor','lcd','display','tour','exposure'))
    frame={x['n']:x for x in disp['captures']}
    orig={x['n']:x for x in lcd['captures']}
    glyph={x['lcd']:x for x in disp['cpir']['pixel_audit']['readings']}
    stats=tour['summary']
    menu=disp['keys']['power_menu']
    acq={x['frame']:x for x in sen['pairs']}
    adc={x['adc']['frame']:x['adc']for x in sen['series']}
    check={}
    def gate(k,v):
        ensure(bool(v),'FAIL '+k)
        check[k]=True
    gate('one_boot',all(d.get('run',d.get('name'))==ident for d in docs.values()) and
         sysr['board']==audit['cp']==r['executable']==sen['cp']==lcd['build'] and
         all(q['build']['executable']==r['executable'] and q['build']['observer']==r['observer']
             and q['build'].get('image',q.get('cp_image_sha256'))==r['image'] for q in (exp,tour,disp)) and
         sysr['ap']==audit['ap']==r['ap_boot']['executable'] and
         sysr['result']==digest(run/'result.json') and r['ap_boot']['power_on']['menu_switch'] is None and
         r['ap_boot']['front_menu'] and all(not r['ap_boot'][k] for k in
             ('external_exposure','service_proxy','lens_injection','power_write','external_init')) and
         not r['service_emulator'] and not r['external_exposure'] and not (run/'switch.in').read_bytes())
    inventory={Path(f).name:v['sha256'] for f,v in read(out/'trace.json').items()}
    for table in [exp['inputs'],tour['inputs'],disp['sources']]:
        for key,want in table.items():
            ensure(want==inventory[key] and want==audit['observed_files'].get(key,inventory[key]),key+' evidence')
    gate('continuous_600s',sysr['pass_system'] and all(sysr['checks'].values()) and
        stats['span_s']>=600 and sysr['lcd']['all_live']['duration_us']>=600_000_000)
    gate('dual_communication',sysr['matched']['lens']>0 and exp['osd']['ends']>=1 and
         exp['osd']['span_us']>=600000000 and exp['osd']['unmatched']==0)
    flow=audit['dst']
    gate('requested_DMA',flow['logged_lanes']==2*len(acq) and flow['logged_distinct_inputs']>=3 and
         min(flow['gic_ack'][k]for k in ('66','68'))>=len(acq)>=3 and min(flow['starts'])>=3 and
         flow['w1c']>=6 and flow['test_pattern_last']['consistent'] and
         flow['irradiance_sha256']==r['target'] and sen['log_sha256']==lcd['source']==audit['observed_files']['exceptions.log'] and
         stats['request_and_arm']>=3 and stats['matched_full_and_center']>=3 and stats['retained_calculated']==0 and
         any(x['pans']==x['distinct_wires']>=3 for x in tour['fixed_response_motion']))
    rf=disp['refresh']
    after=rf['after_menu']
    gate('visible_dynamic_scene',disp['display_witness'] and disp['strict_switches'] and rf['controls_off'] and
         stats['same_field']==stats['scans']==stats['expected_hash']==rf['overall']['fields'] and
         rf['overall']['exact_center']>=3 and not rf['device_mismatch'] and not rf['descriptor_errors'] and
         after['r4_changes']>=2 and after['exact_center']>=3 and not after['differing_retained'] and
         not after['reordered'] and not after['uncovered'] and all(v['r4_changes']>0 for v in rf['host_windows'][:10]))
    gate('menu_return',menu['checked'] and menu['changed_value'] and menu['lcd_timer_complete'] and
         disp['result']['button_page_roundtrip'] and disp['result']['recovered'] and
         not disp['result']['blank_after'] and exp['timer']['requests_1800'][-1]['registration_verified'])
    def tv(n,value):
        x=glyph[n]
        return (x['tv'].split()[0]==value and x['tv_opaque_checked']>0 and x['tv_opaque_different']==0 and
                orig[n]['digest']==frame[n]['sha256'])
    h=exp['manual'][0]
    action=h['command']
    m=h['response']
    gate('manual_shutter',action['op']=='0x401c' and action['arg']==1 and action['accepted_arg_matches'] and
         action['rc']==0 and h['direction_matches_dial'] and
         h['contact']['start']<action['t']<=action['read']<=action['ret']<=action['reader']['t']<=m['converted']['t']<m['ap_done'] and
         m['before']['den']==250 and m['converted']['den']==320 and m['exposure_direction_matches'] and
         m['next_settings']['adc']==143 and adc[141]['agd']==adc[143]['agd'] and adc[141]['lines']>adc[143]['lines'] and
         tv(90,'1/250') and tv(93,'1/250') and tv(94,'1/320') and tv(97,'1/320') and
         frame[93]['r4']==frame[94]['r4'] and frame[97]['source_frame']==143 and
         adc[139]['pan']==adc[203]['pan'] and adc[139]['lux_q12']==adc[203]['lux_q12'] and
         adc[139]['q16']>adc[203]['q16'] and acq[139]['mean']>acq[203]['mean'] and
         frame[93]['source_frame']==139 and frame[157]['source_frame']==203)
    for ix,(old,first,third,settle,sign,tvden)in enumerate([(85,87,93,101,1,800),(101,103,109,113,-1,320)]):
        ev=exp['automatic'][ix];t=ev['cam_ae'];use=ev['ap_receipt']
        traces=[n for n in sorted(adc)if first<=n<=settle]
        gate(('AE_rise','AE_restore')[ix],ev['idt']['step']['frame']==first and
             all(adc[n]['pan']==0 and adc[n]['lux_q12']==adc[first]['lux_q12'] for n in traces) and
             sign*(adc[first]['lux_q12']-adc[old]['lux_q12'])>0 and
             sign*(ev['idt']['step']['weighted']-ev['idt']['before']['weighted'])>0 and
             t['signed_correction']*sign>0 and t['values']['denominator']==tvden and
             adc[first]['host_us']<t['us']['publish']<=t['us']['converted_input']<use['event']['done'] and
             use['sender_and_model'] and use['ap_completed'] and use['event']['denominator']==tvden and
             ev['device']['first_post_decision']['adc']==third and ev['device']['next_gate_opposes_previous'] and
             sign*(adc[settle]['q16']-adc[first]['q16'])<0 and sign*(acq[settle]['mean']-acq[first]['mean'])<0)
    gate('stock_exposure_pixels',all(tv(n,v)for n,v in
         [(32,'1/320'),(44,'1/800'),(51,'1/1000'),(60,'1/320'),(137,'1/320'),(777,'1/320')]))
    gate('panel_publication',digest(V/'bench'/ident/'panel.rgb')==orig[777]['digest'] and
         r['ap_boot']['panel_publications']==lcd['fields'])
    if write:
        for label,src in files.items():
            key='system/'+label if label in ('system','rpc')else 'proof/'+label
            save(out/(key+'.json'),src.read_bytes())
        for f in ('tasks.tsv','windows.tsv'):
            save(out/'system'/f,(p/'system'/ident/f).read_bytes())
        for f in ('ledger.tsv','budget.json','reviews.md','review-129-144.json','review-145-160.json',f'review-161-{i}.json'):
            save(out/'records'/f,(p/f).read_bytes())
        for tag in ('plan','boot','result'):
            f=f'{i}.{tag}.json'
            save(out/'records'/f,(p/'trials'/f).read_bytes())
        for folder,pattern in [('irq',f'*-{i}.*'),('manual',f'{i}-*.json')]:
            for f in (p/folder).glob(pattern):
                if f not in files.values() and f.suffix in ('.json','.md'):
                    save(out/'proof'/folder/f.name,f.read_bytes())
        select=[32,44,51,60,90,93,94,97,103,106,121,128,131,132,134,137,139,141,157,777]
        samples=[]
        for n in select:
            pic=orig[n];path=p/'frames'/pic['preview']
            ensure(digest(path)==pic['png_sha256'],'frame png')
            with Image.open(path)as img:
                ensure(img.mode=='RGB' and img.size==(1024,682) and sha256(img.tobytes()).hexdigest()==pic['digest'],'frame data')
            save(out/'frames'/f'{n}.png',path.read_bytes())
            src=frame[n].get('source_frame')
            samples.append(dict(n=n,field=pic['field'],rgb=pic['digest'],source=src,
                elapsed=round((pic['host']-r['cp_us'])/1e6,3),tv=glyph.get(n,{}).get('tv',''),
                lines=adc[src]['lines']if src in adc else None,pan=adc[src]['pan']if src in adc else None))
        record(out/'samples.json',samples)
        record(out/'acceptance.json',dict(run=ident,checks=check,scope='v0.9 L4 live view, stock menu, manual Tv and automatic exposure',
            same_instance_result_sha256=sysr['result'],log_sha256=sen['log_sha256'],
            versions={k:digest(v)for k,v in files.items()}))
    print(ident,len(check),'checks',', '.join(check))

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('run',type=int)
    a.add_argument('--save',action='store_true')
    opt=a.parse_args();qualify(opt.run,opt.save)
