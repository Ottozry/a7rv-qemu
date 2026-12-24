"""Exercise the exact file import code, using only copies in the temporary staging area."""
import json,tempfile,sys
from pathlib import Path
from v6.firmware import choose,selected,BASE,TITLES
from v6.library import candidates,install,prepare,inspect_image,AT
from stock import digest,FW
from v6.power import preferences
from body_store import directory,decode

native='--v7' in sys.argv
if native:
    from v7.firmware import Boot,choose,selected
    from v6 import library
    def candidates():return (Boot(**vars(b)) for b in library.candidates())
    def install(*args):return Boot(**vars(library.install(*args)))

def reject(cb):
    try:cb()
    except (ValueError,KeyError,OSError):return
    raise AssertionError('expected incompatible item to be rejected')

results={}
orig=choose('stock')
source=FW/'tar/0700_part_image/dev/nflasha15'
inventory=[b for b in candidates()]
assert len(set(v.user for v in inventory))==len(inventory)
for v in inventory:
    assert digest(v.path)==v.sha and inspect_image(v.path)==v.ap
    v.check_body(v.user)
    reject(lambda:v.check_body('main'))
    for other in inventory:
        if v!=other:reject(lambda:v.check_body(other.user))
results['images']={b.key:b.record() for b in inventory}
assert install(source)==orig
assert install(orig.path)==orig
results['partition_rebuilt']=orig.sha
reject(lambda:choose('../invalid'))
reject(lambda:install(BASE/'viewer6.py'))
with tempfile.TemporaryDirectory(dir=BASE/'v6') as tmp:
    t=Path(tmp)
    file=t/'fake.so'
    file.write_bytes(bytes(66000))
    reject(lambda:install(file))
    (t/'firmware.json').write_text(json.dumps(dict(orig.record(),ap='0'*64)))
    reject(lambda:selected(t,orig.user))
    if native:
        for key in ('cp','cpImg','kernel','version'):
            (t/'firmware.json').write_text(json.dumps({**orig.record(),key:'0'*64}))
            reject(lambda:selected(t,orig.user))
        (t/'firmware.json').write_text(json.dumps(orig.record()))
        assert selected(t,orig.user)==orig
        results['v7_identity_rejections']=['cp','cpImg','kernel','version']
with prepare(orig.path) as (tmp,meta):
    for i in [0,AT-3,AT+1080,AT+1112,AT+410652674]:
        with tmp.open('r+b') as f:
            f.seek(i)
            before=f.read(1)
            f.seek(i)
            f.write(bytes([before[0]^255]))
        reject(lambda:inspect_image(tmp))
        with tmp.open('r+b') as f:
            f.seek(i)
            f.write(before)
    assert digest(tmp)==orig.sha
results['rejections']=['non-ELF','wrong boot record','unrelated file','wrong body','invalid key',
                       'prefix','before ext2','superblock','inode size','suffix']
application=BASE/'community/result/appFw_wave.so'
with prepare(application,'library test','stock') as (file,meta):
    assert meta['ap']==choose('ha483').ap and meta['template']==orig.sha
    assert digest(file)==meta['sha256'] and inspect_image(file)==digest(application)
    results['appFw_repacked']=meta
assert install(application,'same profile','ha483')==choose('ha483')
results.update(same_template_reused=True,stock_unchanged=digest(orig.path)==orig.sha)
assert results['stock_unchanged']
(BASE/'proof'/('v7' if native else 'v6')/'imports.json').write_text(json.dumps(results,indent=2))
print('PASS',len(inventory),'profiles, three import formats, invalid and conflicting images rejected')

