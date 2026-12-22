"""Build a separate, aggregate-counter edition for an isolated R5 guest."""
from pathlib import Path
import hashlib,json,sys,subprocess,os
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from build_r5 import sha,shape,require,SRC,TARGET,OUT,PROJ,STOCK
out=here/'out'
target=here/'source/cp-transport'
target.mkdir(exist_ok=True,parents=True)
out.mkdir(exist_ok=True)
os.environ['TMPDIR']=str(out)
baseline=sha(OUT/'sony_virtual_cp_transport.ko')
require(baseline=='183622e7febf733be356c1d41d038c5b59c62b44e21d8a480f38ff63f5b76a08','baseline')
require(sha(SRC/'transport.c')=='4682ba8b465cbb43da76072646f86961beb88756f2862b5bb53ea4ecfef1c6be','upstream transport C')
fw=(STOCK/'fs/nflasha3/vmlinux.bin').read_bytes()
for sym in (b'debugfs_create_u32',b'debugfs_create_u64',b'debugfs_create_dir'):
    require(b'\0'+sym+b'\0' in fw,'debugfs export')
text=(SRC/'transport.c').read_text()
text=text.replace('static u64 accepted, released;','static u64 accepted, released, rejected;')
text=text.replace('    static u64 rejected;\n','')
text=text.replace('int __attribute__((section(".init.text"))) init_module(void) {', (here/'export.c').read_text()+'\nint __attribute__((section(".init.text"))) init_module(void) {')
text=text.replace('    return (int)rc;\n}', '    if (!rc) r5_export_counts();\n    return (int)rc;\n}')
require(text.count('r5_export_counts();')==1,'export insertion')
(target/'transport.c').write_text(text)
(target/'descriptor.S').write_bytes((TARGET/'descriptor.S').read_bytes())
script=(TARGET/'build.py').read_text().replace("'_raw_spin_unlock_irqrestore'}","'_raw_spin_unlock_irqrestore', 'debugfs_create_dir', 'debugfs_create_u64', 'debugfs_create_u32'}")
(target/'build.py').write_text(script)
fixture=(SRC/'test_transport.c').read_text().replace('#include "transport.c"', '#include "transport.c"\n#include "test_exports.c"')
fixture=fixture.replace('assert(!init_module());registration_rc', 'assert(!init_module());assert(ready == 6);registration_rc')
fixture=fixture.replace('assert(init_module() == -1018);','assert(init_module() == -1018);assert(ready == 6);')
fixture=fixture.replace('assert(faulted &&', 'assert(rejected==1);assert(faulted &&')
(target/'test_transport.c').write_text(fixture)
(target/'test_exports.c').write_bytes((here/'test_exports.c').read_bytes())
test=out/'fixture'
subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-pthread','-fsanitize=address,undefined','-fno-omit-frame-pointer',str(target/'test_transport.c'),'-o',str(test)],check=True)
result=subprocess.check_output([str(test)],text=True,timeout=15)
require('reserved_failure_slot=1' in result,'fixture failed')
built=Path(subprocess.check_output([sys.executable,'-B',str(target/'build.py')],text=True).strip())
shape(built)
mod=out/'sony_virtual_cp_transport.ko'
mod.write_bytes(built.read_bytes())
require(sha(mod)==sha(built) and baseline==sha(OUT/'sony_virtual_cp_transport.ko'),'binary identity')
report={'fixture':result.strip(),'module':mod.name,'sha256':sha(mod),'baseline_sha256':baseline,'original_cp_executed':False,'business_acknowledgements':False,'build':str(built.parent.relative_to(here)/'build.json')}
(out/'check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
