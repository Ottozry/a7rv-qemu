"""Generate and verify the metadata-only R5 guest OSAL transport. Never loads a module."""
import json, os, subprocess, sys
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
prior=here.parents[1]/'cp'
sys.path.insert(0,str(prior))
from build_r5 import sha, require, shape, STOCK
src=prior/'counters/source/cp-transport'
target=here/'source/cp-transport'
out=here/'out'
target.mkdir(exist_ok=True,parents=True)
out.mkdir(exist_ok=True)
os.environ['TMPDIR']=str(out)
inputs={
 'transport.c':'225b53d46760d37715504de2a15d663a1250a0165d3eb8caa3fd1375f45a55ac',
 'build.py':'d81e650978e251e476206913ff9122a88b7515ee6d62208d4b6a38518cafb1a0',
 'descriptor.S':'84fde1d87d28e0964ce28cb220663e692dd5ac5e2266130cd216e070a51b59af',
 'test_exports.c':'55f050cc033f149ac478718127be34c73fb24b5ce108f95a8083fa311a92feb9',
 'test_transport.c':'44e4a6134f1b473381007afe69edef54a5d3e6efd20d441763345b747d211263'
}
mod=out/'sony_virtual_cp_transport.ko'
baselines={prior/'out'/mod.name:'183622e7febf733be356c1d41d038c5b59c62b44e21d8a480f38ff63f5b76a08',
           prior/'counters/out'/mod.name:'8ef3d7d751b2c2dce9b378ab5cfe5e67e6a30255e80720fc805dea08c4d3acb7'}
def verify():
    for name, digest in inputs.items(): require(sha(src/name)==digest,name)
    for path, digest in baselines.items(): require(sha(path)==digest,str(path))
verify()
fw=(STOCK/'fs/nflasha3/vmlinux.bin').read_bytes()
for sym in (b'debugfs_create_u32', b'debugfs_create_u64', b'debugfs_create_dir'):
    require(b'\0'+sym+b'\0' in fw,'debugfs symbol')
for name in ('build.py','descriptor.S'):
    (target/name).write_bytes((src/name).read_bytes())
text=(src/'transport.c').read_text()
text=text.replace('static int receive(', (here/'groups.c').read_text()+'\nstatic int receive(')
start=text.index('    u64 sequence = ++accepted')
end=text.index('    u32 slot = ', start)
text=text[:start]+'''    u64 sequence = ++accepted;
    u32 command = 0;
    if (bytes >= 4)
        for (u32 i = 0; i < 4; ++i) command |= (u32)body[i] << (8 * i);
    struct sample event = record_group(source, id, command, bytes);
'''+text[end:]
text=text.replace('sequence, digest;', 'sequence, reserved;').replace('u8 prefix[64];','u8 padding[64];')
text='\n'.join(line for line in text.splitlines() if 'history[slot].digest' not in line and 'history[slot].prefix' not in line)+'\n'
text=text.replace(' message=%p','').replace('id, message, rc);','id, rc);')
pos=text.index('    if (sequence <= 16')
text=text[:pos]+r'''    /* Only use stack snapshots after unlock and release. At most 11 logs per bin. */
    if (event.hits && event.hits <= 1024 && !(event.hits & (event.hits-1)))
        printk("\0016R5_CP_CLASS bin=%u src=%#x dst=%#x cmd=%#x bytes=%u seq=%lu hits=%lu\n",
               event.bin, source, id, command, bytes, sequence, event.hits);
'''+text[pos:]
pos=text.index('    printk("\\0016R5_CP_COUNTERS ready=%d')
text=text[:pos]+(here/'nodes.c').read_text()+'\n'+text[pos:]
text=text.replace('aggregate_only=1','aggregate_only=1 bins=32 metadata_only=1')
require(text.count('body[')==1 and '%p' not in text and 'digest' not in text, 'metadata only')
(target/'transport.c').write_text(text)
fixture=(src/'test_transport.c').read_text().replace('ready == 6','ready == 172')
fixture=fixture.replace('.prefix[','.padding[').replace('== 255','== 0')
pos=fixture.index('    puts("CP_TRANSPORT_OWNERSHIP_PASS')
fixture=fixture[:pos]+(here/'test_groups.c').read_text()+'\n'+fixture[pos:]
(target/'test_transport.c').write_text(fixture)
nodes=(here/'test_nodes.c').read_text()+'\n'+(src/'test_exports.c').read_text()
nodes=nodes.replace('assert((!strcmp(name,"inflight")', '''assert(member(name,ptr,0) || (!strcmp(name,"groups") && ptr==&groups) ||
           (!strcmp(name,"inflight")''')
checks=''.join(f'(!strcmp(name,"{field}") && ptr==&{field}) ||\n           ' for field in ['bytes1504','observed1504','channel1504','ungrouped','recorded'])
nodes=nodes.replace('assert((!strcmp(name,"accepted")','assert(member(name,ptr,1) || '+checks+'(!strcmp(name,"accepted")')
(target/'test_exports.c').write_text(nodes)
test=out/'fixture'
subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-pthread','-fsanitize=address,undefined','-fno-omit-frame-pointer',str(target/'test_transport.c'),'-o',str(test)],check=True)
result=subprocess.check_output([str(test)],text=True,timeout=15)
require('reserved_failure_slot=1' in result and 'CP_GROUP_PASS' in result,'fixture failed')
built=Path(subprocess.check_output([sys.executable,'-B',str(target/'build.py')],text=True).strip())
shape(built)
if not mod.exists(): mod.write_bytes(built.read_bytes())
require(sha(mod)==sha(built),'output exists and differs')
verify()
report={'fixture':result.strip(),'module':mod.name,'sha256':sha(mod),'baselines_verified':list(baselines.values()),'original_cp_executed':False,'business_acknowledgements':False,'build':str(built.parent.relative_to(here)/'build.json')}
(out/'check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
