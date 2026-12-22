"""Verify local boot records. A dynamic linker --list is never a UI pass."""
import hashlib,json,re
from pathlib import Path

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def findings(text):
    marker=lambda expr: bool(re.search(expr,text,re.M))
    threads=sorted(set(re.findall(r'R5_THREAD ([A-Za-z0-9_]+)',text)))
    cpus=re.search(r'Brought up (\d+) CPU',text)
    task=re.search(r'^program: ([^\n( ]+)\(([^)\n]+)\)',text,re.M)
    at=re.search(r'^SEGV \(PC=0x([0-9a-f]+)\)',text,re.M)
    owner=None
    if at:
        pc=int(at[1],16)
        candidates=[lib for lo,hi,lib in re.findall(
            r'^([a-f0-9]+)-([a-f0-9]+) r-x \S+ (\S+\.so(?:\.\d+)*)\s*$',text,re.M)
            if int(lo,16)<=pc<int(hi,16)]
        if len(set(candidates))==1:owner=candidates[0]
    loaded=marker(r'R5_MAP .* r-xp .*/usr/lib/appFw\.so\b|^[\da-f]+-[\da-f]+ r-x \S+ appFw\.so$')
    os_ready='R5_LAB_PROC Linux version 4.9.337-scel' in text and 'R5_LAB_READY' in text
    return dict(kernel=marker(r'^\[ *[0-9.]+\] Linux version 4\.9\.337-scel\b'),cpus=int(cpus[1]) if cpus else None,
        stock_user_space=os_ready and 'R5_LAB_BUSYBOX BusyBox v1.34.1' in text and 'R5_LAB_ECHO_OK' in text,
        modules_ok=len(set(re.findall(r'R5_MODULE_RESULT (\S+) rc=0',text))),
        bootin=marker(r'R5_(?:APP_TASK|PROCESS) /proc/\d+ (?:/usr/bin/)?bootin\.elf|initialize program: /usr/bin/bootin\.elf'),
        im=marker(r'R5_(?:APP_TASK|PROCESS) /proc/\d+ (?:/usr/bin/)?im\.elf|initialize program: /usr/bin/im\.elf|^program: im\.elf\('),
        graphics='CGL-VERSION:' in text and marker(r'R5_MAP .*/libgpe\.so|calling init: /usr/lib/libgpe\.so'),
        threads=threads,appfw_mapping=loaded,appfw_task=marker(r'program: im\.elf\(AppFw\)|R5_THREAD AppFw\b'),
        bt_property_socket='R5_LOCAL_BT_PROPERTY_SOCKET' in text,
        unhandled_ipc_messages=text.count('No snd_msg registered'),
        exception='Entering exception monitor' in text or 'Kernel panic - not syncing' in text or bool(at),
        exception_thread=task[2] if task else None,exception_module=owner,observation_finished='R5_TEST_END' in text,
        menu_frame_verified=False,menu_interaction_verified=False)

def audit(directory,check_archive=True):
    folder=Path(__file__).resolve().parents[1]
    kernel=folder.parent/'固件解包_A7R5_4.00/fs/nflasha3/vmlinux.bin'
    stock=sha(kernel)
    assert stock=='bdb129ad6806e3e33f1a1b9c094c0c97c4940bdea7aa9c09cef18f02e4012e66'
    summary={}
    for meta in sorted(directory.glob('*.json')):
        record=json.loads(meta.read_text(encoding='utf-8'))
        log=meta.with_suffix('.log')
        if not record.get('log_sha256'):continue
        assert sha(log)==record['log_sha256'] and sha(meta.with_suffix('.dtb'))==record['dtb'] and record['kernel']==stock,meta
        cp=folder/'rootfs/out'/(record['mode']+'.cpio')
        info=json.loads((cp.with_suffix('.json') if record['mode'] not in ('full','probe') else cp.parent/'build.json').read_text())
        if 'archives' in info:info=info['archives'][cp.name]
        assert info['sha256']==record['ramfs'],meta
        if cp.is_file() and check_archive:assert sha(cp)==record['ramfs'],cp
        s=findings(log.read_text(errors='replace'))
        summary[meta.stem]=dict(**s,wall_seconds=record['seconds'],log='boot/'+directory.name+'/'+log.name,
            sha256=record['log_sha256'],archive_present=cp.is_file())
    return summary

if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]
    rows=audit(root/'boot/out')
    tests=json.loads((root/'stage1/result.json').read_text(encoding='utf-8'))
    assert tests['passed'] and len(tests['tests'])==4 and all(case['pass'] for case in tests['tests'].values())
    assert rows['probe-high']['kernel'] and rows['full-high']['stock_user_space']
    for mode in ['menu','mounted','property']:
        sample=rows[mode+'-timer']
        assert all(sample[key] for key in ['kernel','stock_user_space','bootin','im','graphics','appfw_mapping','appfw_task']),mode
        assert sample['cpus']==4 and sample['modules_ok']==15 and sample['exception_module']=='libBTUtils.so',mode
    assert rows['property-timer']['bt_property_socket']
    (root/'evidence.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(f'{len(rows)} boot logs checked. BusyBox 4/4. AppFw observed in 3 four-core profiles. Menu not verified.')
