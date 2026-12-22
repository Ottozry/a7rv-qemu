"""Recompute conclusions from frozen offline guest records or one fresh replay."""
import json, re, struct, sys
from pathlib import Path
from profiles import PROFILES, APP
ROOT=Path(__file__).resolve().parent
FW=ROOT.parents[1]/'固件解包_A7R5_4.00'
sys.path[:0]=[str(ROOT.parent/'boot'),str(ROOT/'cp'),str(ROOT/'cp/counters')]
from evidence import findings, sha
from observe import read_status
from read_counts import scan

def check(valid,what):
    if not valid:
        raise ValueError(f'Verification failed: {what}')

def bt_log_function(text):
    """Compare the exception monitor's own reported PC with this one exported symbol."""
    pc=re.search(r'^SEGV \(PC=0x([0-9a-f]+)\)',text,re.M)
    segment=re.search(r'^([a-f0-9]+)-([a-f0-9]+) r-x (0x[0-9a-f]+) libBTUtils\.so\s*$',text,re.M)
    if not pc or not segment or not int(segment[1],16)<=int(pc[1],16)<int(segment[2],16):
        return None
    offset=int(pc[1],16)-int(segment[1],16)+int(segment[3],16)
    path=FW/'fs/nflasha15/lib/libBTUtils.so'
    check(sha(path)+'  '+path.relative_to(FW).as_posix() in (FW/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines(),path)
    data=path.read_bytes()
    table=struct.unpack_from('<Q',data,40)[0]
    size,n=struct.unpack_from('<HH',data,58)
    sections=[struct.unpack_from('<IIQQQQIIQQ',data,table+i*size) for i in range(n)]
    for s in sections:
        if s[1]!=11: continue
        base=sections[s[6]][4]
        for p in range(s[4],s[4]+s[5],s[9]):
            i,_,_,idx,val,length=struct.unpack_from('<IBBHQQ',data,p)
            if idx and val<=offset<val+length and data.startswith(b'_ZN8BTUtils_6BTBlog17BTBlogErrorRecordEhtj\0',base+i):
                return 'BTUtils_::BTBlog::BTBlogErrorRecord'
    return None

def inspect(folder,name):
    check(name in PROFILES,name)
    path=folder/name/'guest.json'
    m=json.loads(path.read_bytes())
    log=path.with_suffix('.log')
    check(m['experiment']==name==m['build']['profile'],path)
    check(sha(log)==m['log_sha256'] and sha(path.with_suffix('.dtb'))==m['dtb'],log)
    check(sha(FW/'fs/nflasha3/vmlinux.bin')==m['kernel']=='bdb129ad6806e3e33f1a1b9c094c0c97c4940bdea7aa9c09cef18f02e4012e66','4.00 kernel')
    check(m['build']['sha256']==m['ramfs'],name+' build')
    init=ROOT/'build'/(name+'.init')
    check(sha(init)==m['build']['init_sha256'],init)
    check(json.loads(init.with_suffix('.json').read_bytes())==m['build'],init.with_suffix('.json'))
    cmd=m['command']
    check(cmd[cmd.index('-nic')+1]=='none' and '-nodefaults' in cmd and '-drive' not in cmd and '-virtfs' not in cmd and '-fsdev' not in cmd, 'offline')
    text=log.read_text(encoding='utf8',errors='replace')
    result=findings(text)
    check(result==m['observations'],name+' serial evidence')
    app=text.partition('R5_BOOTIN_BEGIN')[2]
    traces=[int(n) for n in re.findall(r'VHCI trace=(\d+)\b',text)]
    samples=scan(text)
    panel=dict(standard_node=bool(re.search(r'R5_PRESENT /dev/(fb0|dri/card0)\b|R5_PANEL ',text)),
               fb_empty_samples=len(re.findall(r'R5_FB_LIST\n+R5_FB_END',text)),
               dma330='R5_MODULE_RESULT /kmod/dma330.ko rc=0' in text,
               pcieatu_oops='Internal error: Oops' in text and bool(re.search(r'PC is at .*\[pcieatu\]',text)),
               liro_missing=sorted(set(re.findall(r'liro: Unknown symbol (\w+)',text))),
               input_driver='R5_MODULE_RESULT /usr/kmod/input.ko rc=0' in text,
               input_nodes=sorted(set(re.findall(r'R5_INPUT_NODE (\S+)',text))))
    bt=dict(loopback='R5_HCI_LOOP_OK' in text,
            config_before_app='R5_PRESENT /tmp_bt/bt_conf.cnf' in text.partition('R5_BOOTIN_BEGIN')[0],
            vendor_load=[s for s in text.splitlines() if s.startswith('R5_VENDOR_LOAD ')],
            rome_read_version_unsupported=bool(re.search(r'VHCI trace=3 [^\n]*op=fc00 status=01 [^\n]*rome_version_req=1 plen=1',text)),
            power_request_rc=[int(n) for n in re.findall(r'R5_POWER_REQUEST rc=(-?\d+)',text)],
            power_exit=[int(n) for n in re.findall(r'R5_POWER_EXIT rc=(-?\d+)',text)],
            highest_visible_hci_index=max(traces,default=None),
            filter_socket='R5_BT_SOCKET bt_sock=1' in text or 'R5_WCNSS_SOCKET_OBSERVED' in text,
            bind='R5_PTS_BIND_OK' in text,uart_live_after_start='R5_UART_ALIVE' in app,
            uart_missing_after_start='R5_UART_UNAVAILABLE' in app,
            hal_open='R5_HAL_OPEN rc=0 device=1' in text,
            stock_callbacks='R5_HAL_CALLBACKS stock=1 size=144' in text,
            hal_init_rc=[int(n) for n in re.findall(r'R5_HAL_INIT rc=(-?\d+)',text)],
            hal_close='R5_HAL_CLOSE rc=0' in text,
            hal_preflight_exit=[int(n) for n in re.findall(r'R5_STOCK_INIT_EXIT rc=(-?\d+)',text)],
            app_default_library_observed='libbluetoothdefault.so' in app,
            app_loader_inits=sorted(set(re.findall(r'R5_LOADER_INIT .*calling init: /usr/lib/(\w+\.so)',app))))
    panel['open_devices']=sorted(set(re.findall(r'^R5_DEVICE_OPEN (/dev/\S+)$',app,re.M)))
    panel['runtime']=[dict(name=n,user=int(u),system=int(s),cpu=int(c)) for n,u,s,c in
        re.findall(r'^R5_TICKS (\w+) user=(\d+) system=(\d+) cpu=(\d+)$',app,re.M)]
    panel['thread_samples']=[dict(name=n,state=s,voluntary=int(v),preemptions=int(p),wait=w) for n,s,v,p,w in
        re.findall(r'^R5_TASK_STATE (\w+) state=(\w) voluntary=(\d+) preemptions=(\d+) wait=(\w*)$',app,re.M)]
    return dict(log=log.relative_to(ROOT).as_posix(),sha256=m['log_sha256'],ramfs=m['ramfs'],
                snapshots=app.count('R5_SAMPLE delay='),uipc_warnings=sorted(set(re.findall(r'uipc: warning ret = (-\d+)',text))),
                seconds=m['seconds'],boot=result,reported_function=bt_log_function(text),
                bluetooth=bt,cp=read_status(text),counter_samples=samples['samples'],
                dropped_counter_lines=len(samples['discarded']),display=panel)

def report(row):
    obs=row['boot']
    last=(row['counter_samples'] or [{}])[-1]
    return dict(os=obs['stock_user_space'],app=obs['im'],thread=obs['exception_thread'],
                stop=row['reported_function'] or ('pcieatu' if row['display']['pcieatu_oops'] else obs['exception_module']),
                hal_init=row['bluetooth']['hal_init_rc'],missing_sender=obs['unhandled_ipc_messages'],
                cp_accepted=last.get('accepted'),cp_released=last.get('released'),
                frame=obs['menu_frame_verified'],interaction=obs['menu_interaction_verified'])

def verify():
    rows={n:inspect(ROOT/'runs',n) for n in PROFILES}
    rows['repeat']=inspect(ROOT/'repeat','combined')
    for n,r in rows.items():
        check(r['boot']['stock_user_space'] and r['boot']['cpus']==4,n)
        print(n,json.dumps(report(r),separators=(',',':')))
    for n in APP:
        check(rows[n]['boot']['im'] and (rows[n]['reported_function'] or rows[n]['boot']['observation_finished']),n)
    check([rows[n]['cp']['missing_sender_all'] for n in ('board','hci','transport','joint')]==[26,26,0,0],'2x2')
    check(rows['native']['bluetooth']['uart_missing_after_start'],'native')
    check(rows['serial']['bluetooth']['uart_live_after_start'],'serial')
    for n in ('lazy','combined','watch','clean','no_config'):
        b=rows[n]['bluetooth']
        check(b['hal_open'] and b['stock_callbacks'] and b['hal_init_rc']==[0] and b['hal_close'] and b['hal_preflight_exit']==[0],n)
    check(rows['isolate']['display']['pcieatu_oops'],'isolate')
    check(rows['combined']['ramfs']==rows['repeat']['ramfs'],'identical combined archives')
    check(rows['cold']['reported_function'] and not rows['cold']['bluetooth']['hal_init_rc'],'no-preflight control')
    check(rows['no_bridge']['boot']['observation_finished'] and rows['no_bridge']['snapshots']==5 and
          rows['no_bridge']['cp']['missing_sender_all']==90 and rows['clean']['cp']['missing_sender_all']==0,
          'no-bridge control')
    check([rows[n]['counter_samples'][-1]['released'] for n in ('combined','repeat','clean')]==[79,81,90],
          'recorded notification totals')
    check(rows['no_config']['reported_function'] and not rows['no_config']['bluetooth']['config_before_app'],'configuration control')
    check(rows['rome']['bluetooth']['rome_read_version_unsupported'] and rows['rome']['bluetooth']['power_exit']==[142],'Rome version request')
    for n in ('clean','watch'):
        check(rows[n]['boot']['observation_finished'] and rows[n]['bluetooth']['config_before_app'] and rows[n]['snapshots']==5,n)
    ticks=[s['user'] for s in rows['clean']['display']['runtime'] if s['name']=='MPGRM_GPE0']
    check(len(ticks)==5 and ticks[-1]>ticks[0],'GPE thread accounting')
    for n in ('combined','repeat'):
        check(rows[n]['snapshots']==7 and rows[n]['boot']['observation_finished'] and not rows[n]['boot']['exception'],n)
    for n in ('ui4','combined','repeat','clean','watch'):
        c=rows[n]['counter_samples']
        check(len(c)>=2 and c[-1]['accepted']>c[0]['accepted'] and all(s['accepted']==s['released'] and not s['faulted'] for s in c),n)
    out=ROOT/'results.json'
    out.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print('Verified',len(rows),'frozen records.',out)
if __name__=='__main__':verify()
