"""Generate a QEMU-only transport using published thread APIs. Never loads a module."""
import json,os,re,sys,subprocess
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[2]/'cp'))
from build_r5 import sha,shape,require,STOCK
src=here.parent/'source/cp-transport'
target=here/'source/cp-transport'
out=here/'out'
target.mkdir(parents=True,exist_ok=True)
out.mkdir(exist_ok=True)
os.environ['TMPDIR']=str(out)
mod=out/'sony_virtual_cp_transport.ko'
prior=here.parent/'out'/mod.name
base='efe92e19690369c6e200c5622365d00d115b7a0cefa239e92afe6fdeeff1fa5d'
require(sha(prior)==base,'group module')
manifest={line.split(maxsplit=1)[1]:line.split()[0] for line in (here.parents[3]/'reference/repo-manifest.txt').read_text().splitlines() if len(line.split(maxsplit=1))==2}
def hdr(rel):
    p=here/'headers'/rel
    require(sha(p)==manifest['source/persistent-flash/abi/source/'+rel],rel)
    return p.read_text()
current=hdr('arch/arm64/include/asm/current.h')
thread=hdr('arch/arm64/include/asm/thread_info.h')
pid=hdr('include/linux/pid.h')
sched=hdr('include/linux/sched.h')
preempt=hdr('include/linux/preempt.h')
require('return (struct task_struct *)read_sysreg(sp_el0);' in current,'current')
require('struct task_struct {\n#ifdef CONFIG_THREAD_INFO_IN_TASK' in sched and 'struct thread_info thread_info;' in sched,'thread info')
require('__get_task_comm(char *to, size_t len, struct task_struct *tsk);' in sched and '__task_pid_nr_ns(tsk, PIDTYPE_PID, NULL);' in sched,'task ABI')
api='\n'.join((
    '/* SPDX-License-Identifier: GPL-2.0-only */',
    re.search(r'#define TASK_COMM_LEN\s+\d+',sched)[0],
    re.search(r'#define PREEMPT_NEED_RESCHED\s+0x\w+',preempt)[0],
    re.search(r'enum pid_type\s*\{[^}]*\};',pid)[0],
    '#ifdef __aarch64__',
    re.search(r'typedef unsigned long mm_segment_t;',thread)[0],
    re.search(r'struct thread_info \{[^}]*\};',thread)[0],
    '#endif',
    (here/'caller.c').read_text()))
fw=(STOCK/'fs/nflasha3/vmlinux.bin').read_bytes()
for sym in (b'__get_task_comm', b'__task_pid_nr_ns'):
    require(fw.count(b'\0'+sym+b'\0')==1,'kernel task symbol')
for name,digest in {'build.py':'d81e650978e251e476206913ff9122a88b7515ee6d62208d4b6a38518cafb1a0',
    'descriptor.S':'84fde1d87d28e0964ce28cb220663e692dd5ac5e2266130cd216e070a51b59af',
    'transport.c':'5b2b792c4e03f9761526cb88c16494af97dcb1fbf0d3b26ec99e8544062f45ec',
    'test_exports.c':'9da91cb8ab9793b0962a892e4e8f028740cba66304a7f800d598cd1a0bace914',
    'test_transport.c':'b67186eda692d788a896db243841d09e833871faccd911d9b79192399cad9126'}.items():
    require(sha(src/name)==digest,name)
for name in ('descriptor.S','test_exports.c'):
    (target/name).write_bytes((src/name).read_bytes())
script=(src/'build.py').read_text().replace("'debugfs_create_u32'}","'debugfs_create_u32', '__get_task_comm', '__task_pid_nr_ns'}")
(target/'build.py').write_text(script)
body=(src/'transport.c').read_text().replace('static int receive(',api+'\nstatic int receive(')
body=body.replace('    u64 sequence = ++accepted;', '''    u64 sequence = ++accepted;
    const int sample_caller = id==WATCH_DEST && !caller_seen;
    const u32 depth = sample_caller ? r5_depth() : 0;
    if (sample_caller) caller_seen=1;''')
body=body.replace('    /* Sender success', '    if (sample_caller) r5_report_context(sequence,depth);\n    /* Sender success')
require(body.count('r5_report_context(sequence,depth)')==1,'observer')
(target/'transport.c').write_text(body)
fixture=(src/'test_transport.c').read_text()
fixture=fixture.replace('return 7;','++fake_depth;return 7;').replace('assert(!pthread_mutex_unlock(&mutex));','--fake_depth;assert(!pthread_mutex_unlock(&mutex));')
fixture=fixture.replace('int printk(const char *format, ...) { (void)format;return 0; }',r'''#include <stdarg.h>
static unsigned reported,uncertain;
int printk(const char *format, ...) {
    if (strstr(format,"R5_CP_CALLER ")) {
        char buf[128];va_list args;
        va_start(args,format);vsnprintf(buf,sizeof(buf),format,args);va_end(args);
        assert(strstr(buf,"dst=0x912503d0 seq=2 tid=123 comm=Fixture Thread\n"));
        ++reported;
    }
    if (strstr(format,"R5_CP_CALLER_UNCERTAIN")) ++uncertain;
    return 0;
}''')
fixture=fixture.replace('0x92b4086fU, 0x9092083fU','WATCH_DEST, WATCH_DEST')
fixture=fixture.replace('    pthread_t threads[2];','''    assert(caller_seen==1 && reported==1 && !uncertain);
    r5_report_context(99,0);
    r5_report_context(99,2);
    fake_depth=1;
    r5_report_context(99,1);
    fake_depth=0;
    assert(uncertain==3 && reported==1);
    puts("CP_CALLER_PASS target_only=1 once=1 inconclusive=3");
    pthread_t threads[2];''')
(target/'test_transport.c').write_text(fixture)
test=out/'fixture'
subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-pthread','-fsanitize=address,undefined','-fno-omit-frame-pointer',str(target/'test_transport.c'),'-o',str(test)],check=True)
result=subprocess.check_output([str(test)],text=True,timeout=15)
require('CP_CALLER_PASS' in result and 'CP_GROUP_PASS' in result and 'reserved_failure_slot=1' in result,'fixture')
built=Path(subprocess.check_output([sys.executable,'-B',str(target/'build.py')],text=True).strip())
shape(built)
if not mod.exists(): mod.write_bytes(built.read_bytes())
require(sha(mod)==sha(built) and sha(prior)==base,'module integrity')
report=dict(module=mod.name,sha256=sha(mod),parent_sha256=base,build=str(built.parent.relative_to(here)/'build.json'),fixture=result.strip(),business_acknowledgements=False,original_cp_executed=False)
(out/'check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
