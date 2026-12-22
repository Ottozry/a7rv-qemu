"""Build read-only instrumentation profiles atop the phase-4 clean RAM guest."""
import json,stat,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from build_guest import guest_items, Item, build, digest, check

MODES=('survey','events','links','panel','lcd','origin')
def make(name,expected=None):
    check(name in MODES,name)
    items,extras=guest_items('clean')
    script=items['init'].data
    check(digest(script)==json.loads((ROOT.parent/'runs/clean/guest.json').read_bytes())['build']['init_sha256'],'base clean init')
    def replace(a,b):
        nonlocal script
        check(script.count(a)==1,a)
        script=script.replace(a,b)
    def before(a,b):
        replace(a,b+b'\n'+a)
    def add(src,target,mode=0o644):
        data=(ROOT/src).read_bytes()
        check(len(data)>0,src)
        items[target]=Item(stat.S_IFREG|mode,data)
        extras[target]=digest(data)
    replace(b'for delay in 1 5 10 15 30;',b'for delay in 2 4 8;')
    before(b'echo R5_DEVICE_HANDLES\n',b'''if [ "$delay" = 4 ]; then
    echo R5_DISPLAY_OBSERVE
    busybox grep -E '(/dev/|/libgpe\\.so|/libObj\\.so|/appFw\\.so|/libIMDB\\.so|/libosal_uipc\\.so)' "$pr/maps" | busybox sed 's/^/R5_GFX_MAP /'
    busybox grep -iE 'gpe|grm|liro|lcd|dma330|display|ldec' /proc/interrupts | busybox sed 's/^/R5_IRQ /'
    for node in /dev/ldec /dev/grm_ma /dev/dma330 /dev/liro /dev/fb0 /dev/gpe /dev/input/*; do
        if [ -e "$node" ]; then echo "R5_GFX_NODE $node"; fi
    done
fi''')
    if name!='survey':
        add('tasks/out/tasks','simulation/tasks',0o755)
        add('cp/out/sony_virtual_cp_transport.ko','simulation/sony_virtual_cp_transport.ko')
        add('cp/groups.sh','simulation/groups.sh')
        before(b'r5_cp_counters setup',b'. /simulation/groups.sh\nr5_cp_groups pre')
        before(b'    r5_cp_counters before_sample',b'    r5_cp_groups sample')
        before(b'echo R5_DISPLAY_OBSERVE',b'    /simulation/tasks "$' + b'{pr##*/}" 2')
        before(b'echo R5_TEST_END',b'r5_cp_groups end\nr5_cp_table end')
    if name in ('links','panel','lcd','origin'):
        before(b'load_module /usr/kmod/osal_utm.ko',b'load_module /usr/kmod/pcieatu.ko')
        before(b'for name in kikilog',b'load_module /usr/kmod/icdt.ko')
        before(b'echo R5_TEST_END',b'''r5_cp_counters final
busybox grep -E '^(liro|pcieatu|icdt|dma330|ldec) ' /proc/modules
busybox grep -iE 'liro|gpe|ldec|^[ ]*5[4567]:' /proc/interrupts | busybox sed -n '1,12p' ''')
    if name in ('panel','lcd','origin'):
        before(b'load_module /usr/kmod/osal_utm.ko',b'load_module /usr/kmod/ldec.ko')
        before(b'echo R5_DISPLAY_OBSERVE',b'''    busybox grep -E 'r-xp .*/(libupdaterufp|libIMDB|libObj|libgpe|appFw)\\.so$' "$pr/maps" | busybox sed 's/^/R5_MAP /'
    busybox ls -l /proc/osal /proc/osal/uipc /proc/liro 2>/dev/null | busybox sed -n '1,24p' ''')
        before(b'echo R5_TEST_END',b'''busybox grep -iE 'liro-(54|69|32)$|ldec' /proc/interrupts | busybox sed 's/^/R5_FINAL_IRQ /' ''')
        replace(b'for delay in 2 4 8;',b'for delay in 2 4 8 15;')
    if name in ('lcd','origin'):
        add('lcd/out/panel-check','simulation/panel-check',0o755)
        before(b'echo R5_DISPLAY_OBSERVE',b'/simulation/panel-check || echo "R5_FB_CHECK_RC=$?"')
        before(b'echo R5_TEST_END',b'/simulation/panel-check || echo "R5_FB_CHECK_RC=$?"')
    if name=='origin':
        add('cp/caller/out/sony_virtual_cp_transport.ko','simulation/sony_virtual_cp_transport.ko')
    items['init']=Item(stat.S_IFREG|0o755,script)
    out=ROOT/'build'
    out.mkdir(exist_ok=True)
    raw=build.encode(items)
    build.verify(raw,items)
    info=dict(profile=name,sha256=digest(raw),size=len(raw),init_sha256=digest(script),devices=extras)
    if expected is not None:
        check(info==expected,'Archive differs from original record, review source or device changes')
    (out/(name+'.init')).write_bytes(script)
    (out/(name+'.cpio')).write_bytes(raw)
    (out/(name+'.json')).write_text(json.dumps(info,indent=2)+'\n')
    print(name,info['sha256'])
if __name__=='__main__':make(sys.argv[1])
