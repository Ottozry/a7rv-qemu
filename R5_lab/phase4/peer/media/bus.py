"""Run the stock AP driver against the in-process, RAM-only PCI endpoint."""
from pathlib import Path
import stat
from build import Item
P=Path(__file__).resolve().parents[1]
def configure(files,base,direct=False):
    del files['nmnt/sony_virtual_cp_transport.ko']
    del files['nmnt/groups.sh']
    for tag in ('power','bus','lens'):
        src=tag+'-link'+('-memory'if tag=='power' and base=='osmemory' else '')
        files['nmnt/'+tag]=Item(stat.S_IFREG|0o755,(P/'out'/'mounts'/src).read_bytes())
    path='nmnt/board/insmod_drv2'
    text=files[path].data.decode('ascii')
    if direct:
        # The old local MPR address helper handled an 80-byte lookup.
        # Stock LIRO does not emit this call, and owns its own memory.
        del files['nmnt/bus']
        text=text.replace('( /nmnt/bus ; echo "R5_BUS_EXIT rc=$?" ) &','')
        if '/nmnt/bus ' in text:raise ValueError('unused address helper')
    text=text.replace('load_module /nmnt/sony_virtual_cp_transport.ko','''load_module "$@"
for pin in 91 92; do
    irq_path=/proc/irq/$pin/smp_affinity
    if [ -w "$irq_path" ]; then
        echo 4 > "$irq_path" || fail virtual_pcie_irq
        echo "R5_BUS_AFFINITY irq=$pin mask=$(busybox cat "$irq_path")"
    fi
done''')
    text=text.replace('sony_virtual_cp_transport ','pcie_if ')
    text=text[:text.index('# Guest only, read these six')] + '''r5_cp_counters() {
    busybox grep -E 'pcie_ep_int|PCIeDMAC|liro|^ *9[12]:' /proc/interrupts | busybox sed "s/^/R5_BUS_IRQ $1 /"
}
''' + text[text.index('r5_cp_counters setup'):]
    if 'load_module "$@"\nfor pin' not in text or 'sony_virtual_cp_transport' in text or any(k.endswith('.ko')for k in files):
        raise ValueError('unexpected non-firmware module')
    files[path]=Item(stat.S_IFREG|0o444,text.encode('ascii'))
