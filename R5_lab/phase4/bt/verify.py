"""Artifact, firmware and guest-only HCI diagnostics. No controller access."""
from pathlib import Path
import hashlib, json, re

BT=Path(__file__).resolve().parent
LAB=BT.parents[1]
FS=LAB.parent/'固件解包_A7R5_4.00'/'fs'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def check(test,name):
    if not test: raise ValueError(name)

def verify_files():
    sums=set((LAB/'reference'/'repo-manifest.txt').read_text().splitlines())
    refs={}
    for fn in ('virtual-hci.c','test-virtual-hci.c','start-bt-virtual.sh','LICENSE'):
        short=fn if fn=='LICENSE' else 'runtime/analysis/'+fn
        refs[fn]=sha(BT/fn)
        check(refs[fn]+'  '+short in sums,fn)
    fw={i['path']:i for i in json.loads((FS/'nflasha15_manifest.json').read_text(encoding='utf-8-sig'))['entries_meta']}
    check('/bin/bsa_server' not in fw,'Reevaluate BSA support')
    bsa='4e2c75171967ceaf99ddc5f63dde64a905035802c39da16d8b4f2cb560a230ea'
    check(not any(i.get('sha256')==bsa for i in fw.values()),'Unexpected BSA binary')
    found={}
    for path,strings in {
        '/bin/startBTCore.sh':['btproperty.elf'],
        '/bin/btproperty.elf':['/tmp_bt/btprop'],
        '/bin/wcnssfilter.elf':['/dev/ttyAMA3','/tmp_bt/bt_sock'],
        '/lib/libbluetoothdefault.so':['/usr/lib/libbt-vendor.so'],
        '/lib/libbt-vendor.so':['/tmp_bt/btprop','/usr/bin/wcnssfilter.elf','/dev/ttyAMA3','/tmp_bt/bt_sock'],
        '/lib/libInfraBluetoothCore.so':['/dev/ttyAMA3','/usr/bin/bt_stack.conf'],
    }.items():
        p=FS/'nflasha15'/path.lstrip('/')
        check(fw[path]['sha256']==sha(p),path)
        check(all(s.encode() in p.read_bytes() for s in strings),path)
        found[path]={'sha256':sha(p),'strings':strings}
    built={}
    for row in (BT/'out/build.sha256').read_text().splitlines():
        h,n=row.split()
        check(n in ('out/hci-check','out/virtual-hci') and sha(BT/n)==h,n)
        label=(BT/(n+'.elf.txt')).read_text(encoding='ascii')
        check('AArch64' in label and 'GLIBC_2.17' in label and 'ld-linux-aarch64.so.1' in label,n)
        built['simulation/'+Path(n).name]=h
    check(len(built)==2,'expected two AArch64 artifacts')
    check((BT/'out/test.txt').read_text().startswith('PASS:'),'host core')
    rh,rn=(BT/'out/virtual-rome.sha256').read_text().split()
    check(rn=='out/virtual-rome' and sha(BT/rn)==rh,'virtual-rome')
    check((BT/'out/test-rome.txt').read_text().startswith('PASS:'),'Rome classification')
    src=(BT/'out/virtual-rome.c').read_text()
    src=src.replace('#include "../rome-observer.h"\n','')
    src=src.replace('    if (op==0xfc00) fprintf(stderr," rome_version_req=%d plen=%zu",is_rome_version(op,p,n),n);\n','')
    check(src==(BT/'virtual-hci.c').read_text(),'controller changes beyond diagnostic labels')
    return {'sources':refs,'stock_files':found,'models':built,'bsa_server_in_system_app_partition':False,
        'rome_observer_sha256':rh,'rome_classifier_sha256':sha(BT/'rome-observer.h')}

def collect(meta,models):
    info=json.loads(meta.read_text())
    if not all(info['build']['devices'].get(k)==v for k,v in models.items()):
        return None
    path=meta.with_suffix('.log')
    check(sha(path)==info['log_sha256'],str(path))
    text=path.read_text(errors='replace')
    got={int(i):{'opcode':cmd,'status':rc}
        for i,cmd,rc in re.findall(r'VHCI trace=(\d+) policy=\S+ VHCI op=(\w{4}) status=(\w{2})',text)}
    own=bool('R5_HCI_LOOP_OK' in text and got.get(1)==dict(opcode='0c03',status='00') and got.get(2)==dict(opcode='1001',status='00'))
    return dict(sha256=sha(path),kernel=info['observations']['kernel'],virtual_pty_verified=own,
           tty_link='R5_HCI_ATTACHED' in text,guest_only_commands={i:x for i,x in got.items() if i>2},
           controller_sha256=models['simulation/virtual-hci'],
           rome_query=('rome_version_req=1 plen=1' in text) if 'rome_version_req=' in text else None,
           stock_filter_started='R5_WCNSS_SPAWN' in text,bt_property_socket='R5_LOCAL_BT_PROPERTY_SOCKET' in text,
           bt_socket='R5_BT_SOCKET bt_sock=1' in text or 'R5_WCNSS_SOCKET_OBSERVED' in text,
           control_socket='R5_BT_SOCKET wcnssfilter_ctrl=1' in text,
           terminal_samples_after_attach=text.count('R5_UART_ALIVE'),
           terminal_lost='R5_UART_UNAVAILABLE' in text,
           menu_frame=info['observations']['menu_frame_verified'])

def main():
    d=verify_files()
    runs={}
    for meta in sorted((BT.parent/'runs').glob('*/guest.json')):
        row=collect(meta,d['models'])
        if row is None:
            row=collect(meta,{**d['models'],'simulation/virtual-hci':d['rome_observer_sha256']})
        if row is not None:runs[meta.parent.name]=row
    d['profiles']=runs
    if 'wcn' in runs:
        sample=runs['wcn']
        check(all(sample[k] for k in ('kernel','virtual_pty_verified','tty_link','stock_filter_started','bt_property_socket','bt_socket')), 'isolated wcn')
    if 'rome' in runs:
        sample=runs['rome']
        check(all(sample[k] for k in ('kernel','virtual_pty_verified','tty_link','rome_query')), 'Rome request missing')
        check(sample['guest_only_commands'].get(3)==dict(opcode='fc00',status='01'),'Rome unsupported response')
    (BT/'out/evidence.json').write_text(json.dumps(d,indent=2,sort_keys=True)+'\n')
    print('Source, ABI labels, stock hashes and model binaries verified.')
    for mode,s in runs.items():
        print(mode,'loop',s['virtual_pty_verified'],'bt_sock',s['bt_socket'],'guest HCI traces after loop',len(s['guest_only_commands']))
if __name__=='__main__':main()
