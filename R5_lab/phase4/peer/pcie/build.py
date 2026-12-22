"""Build the additional virtual PCIe model objects in the private temporary tree."""
from pathlib import Path
import sys
import subprocess as sp
from .reference import FILES,BASE_DIR,ATU_DIR,item
D=Path(__file__).resolve().parent

def topology(src):
    mark='static void machvirt_init(MachineState *machine)'
    place='    create_pcie(vms);'
    if src.count(mark)!=1 or src.count(place)!=1:raise ValueError('virt.c hook')
    return src.replace(mark,(D/'wire.inc').read_text()+'\n'+mark).replace(place,
                                         place+'\n    r5_pcie_wire(vms,sysmem);')

def instrument(src,name):
    def after(s,token,line):
        if s.count(token)!=1:raise ValueError('trace site changed: '+token)
        return s.replace(token,token+'\n'+line)
    # 7RM5 LIRO reads back its written select register. Keep this
    # unconnected storage separate from the three PCIe selectors.
    if name=='test_pcie_peer.c':
        src=after(src,'pc->vendor_id=PCI_VENDOR_ID_REDHAT; pc->device_id=PCI_DEVICE_ID_REDHAT_TEST;',r'''#ifdef R5_TRANSPORT
    /* Only our offline board. The original pci_ep_cp.ko matches this pair. */
    pc->vendor_id=0x1556; pc->device_id=0x1100;
#endif''')
        src=after(src,'error_setg(errp,"PCIe test capability could not be created");',r'''        return;
    } else {
        pcie_cap_fill_link_ep_usp(device,QEMU_PCI_EXP_LNK_X4,QEMU_PCI_EXP_LNK_8GT,false);''')
    if name=='ccf.h':
        src=after(src,'uint32_t mux[3];','    uint32_t image_mux, image_div[3];')
    if name=='ccf.c':
        # The reference contains just the PCIe gate masks. The camera's
        # imaging firmware sets and clears its own bits in bank seven.
        if src.count('*mask = gate_masks[index];')!=1:raise ValueError('CCF gate layout')
        src=src.replace('*mask = gate_masks[index];',
                        '''*mask = index == 7 ? UINT32_MAX : gate_masks[index];
#ifdef R5_AV_TABLE
        /* Sony av-cam.bin 4.00 scu_clk_enable, 91 entries at 0x3eb130 */
        static const uint32_t av_mask[9] = {0x1c0,0,0x10f,0xc0000,
            0x3fffff,0xdf7c7,0xf1effb,0,0x3efbefbe};
        *mask |= av_mask[index];
#endif''')
        # The imaging side reads after a clock gate update to drain posted
        # writes. Both aliases return current status for this bank only.
        src=src.replace('word == NULL || (port != STATUS && port != DIRECT)',
                        'word == NULL || (port != STATUS && port != DIRECT && word != &state->gates[7])')
        src=after(src,'*port = offset & 0xfU;',r'''    if (offset >= 0x100 && offset <= 0x108) {
        *mask = UINT32_MAX;
        *port = DIRECT;
        return &state->image_div[(offset-0x100)/4];
    }
    if (offset == 0x204) {
        *mask = UINT32_MAX;
        *port = DIRECT;
        return &state->image_mux;
    }''')
    if name=='sony_pcidma.c':
        src='extern void r5_dma_route_info(void);\nextern void r5_record_event(_Bool good);\n'+src
        src=after(src,'#include "backup_peer.h"','''#ifdef R5_PANEL_DMA
#include "scan.h"
#endif''')
        src=after(src,'struct sony_backup_dma_snapshot read4;','''#ifdef R5_PANEL_DMA
    R5Scan scan;
#endif''')
        src=after(src,'s->executing=true;','''#ifdef R5_PANEL_DMA
    if(offset==0x10 && value==5) r5_scan_begin(&s->scan);
#endif''')
        src=after(src,'int rc=sony_edma_register(&s->state,&s->bus,offset,&data,1);','''#ifdef R5_PANEL_DMA
    if(s->scan.tx)r5_scan_end(&s->scan,&s->pci_as,&s->state.last[0][5],rc);
#endif''')
        for op,hook in [('read','s->scan.last=address;'),('write','r5_scan_chunk(&s->scan,address,bytes,size);')]:
            token='return address_space_'+op+'(as,address,MEMTXATTRS_UNSPECIFIED,bytes,size)!=MEMTX_OK;'
            if src.count(token)!=1:raise ValueError('EDMA '+op+' tap missing')
            domain='SONY_EDMA_LOCAL' if op=='read' else 'SONY_EDMA_PCI'
            src=src.replace(token,'#ifdef R5_PANEL_DMA\n    if(s->scan.tx && domain=='+domain+') '+hook+'\n#endif\n    '+token)
        src=after(src,'s->executing=false;\n    qemu_set_irq(s->irq,sony_edma_irq(&s->state));',
            r'''    static unsigned writes;
#ifdef R5_TRANSPORT
    /* Channel 0 can transfer thousands of IPC descriptors before the
     * first record or display transaction. Retain the latter explicitly. */
    extern void r5_link_io(uint64_t off,uint32_t channel,int rc);
    r5_link_io(offset,value,rc);
    static unsigned panel_edges, panel_acks;
    bool sample=writes++<135 || rc || (offset>=0xb00 && offset<=0xb24) ||
        (offset==0x30 && value==4) || (offset==0xac && value==0x100010) ||
        (offset==0x10 && value==5 && panel_edges++<5) ||
        (offset==0x58 && value==0x200020 && panel_acks++<5);
    if(sample)
#else
    if(writes++<150)
#endif
        fprintf(stderr,"\nR5_EDMA off=%x val=%x rc=%d irq=%d\n",
                (unsigned)offset,(unsigned)value,rc,sony_edma_irq(&s->state));
    if(offset==0x10||offset==0x30||offset==0x54||offset==0xa8)r5_dma_route_info();
    if(offset==0x30 && value==4)
        fprintf(stderr,"\nR5_LINK_READ4 n=%u done=%u status=%d\n",
                (unsigned)s->read4.requested,(unsigned)s->read4.copied,(int)s->read4.result);
    bool good=false;
    if(!rc && offset==0x30 && value==4 && s->read4.source==0x404000000ULL &&
       s->read4.destination==0x4040ef000ULL && s->read4.requested==0x154375 &&
       s->read4.copied==s->read4.requested && !s->read4.result && s->read4.mode==8) {
        const size_t n=s->read4.requested;
        g_autofree uint8_t *a=g_malloc(n),*b=g_malloc(n);
        if(address_space_read(&s->pci_as,s->read4.source,MEMTXATTRS_UNSPECIFIED,a,n)==MEMTX_OK &&
           address_space_read(&s->local_as,s->read4.destination,MEMTXATTRS_UNSPECIFIED,b,n)==MEMTX_OK){
            g_autofree char *digest=g_compute_checksum_for_data(G_CHECKSUM_SHA256,b,n);
            good=!memcmp(a,b,n) &&
                !strcmp(digest,"c34ca8217e45d192d411e7c459fd6ce25cc5ca95e6c3129e61bb0c6155f04b2d");
            fprintf(stderr,"\nR5_FRAME_DMA readback=%u matches=%d sha256=%s\n",
                    (unsigned)n,!memcmp(a,b,n),digest);
        }
    }
    if(offset==0x30 && value==4)r5_record_event(good);''')
    if name=='qemu_phy_init.c':
        src=src.replace('    struct sony_ccf_state ccf;', '''    struct sony_ccf_state ccf;
#ifdef R5_IMAGE_CLOCK
    R5ImageClock image_clock;
#endif''')
        src=after(src,'#include "system/address-spaces.h"', '''#ifdef R5_IMAGE_CLOCK
#include "image_clock.h"
#endif''')
        src=after(src,'sony_ccf_init(&s->ccf);', '''
#ifdef R5_IMAGE_CLOCK
    s->image_clock=(R5ImageClock){0};
#endif
    ''')
        src=after(src,'if(size!=4 || address&3)goto reject;',r'''#ifdef R5_IMAGE_CLOCK
    if(address==R5_PLL_ADDRESS) {
        R5ImageClock *c=&s->image_clock;
        bool was=c->active;
        int64_t now=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
        *value=r5_clock_read(c,now);
        if(!was&&c->active&&c->transitions<=16)
            fprintf(stderr,"\nR5_PLL lock=%x polls=%u ns=%"PRId64"\n",
                    (unsigned)*value,c->polls,now-c->at);
        return MEMTX_OK;
    }
#endif''')
        src=after(src,'if(size!=4 || address&3 || value>UINT32_MAX)goto reject;',r'''#ifdef R5_IMAGE_CLOCK
    if(address==R5_PLL_ADDRESS) {
        R5ImageClock *c=&s->image_clock;
        unsigned prior=c->transitions;
        r5_clock_write(c,(uint32_t)value,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL));
        if(prior!=c->transitions&&prior<16)
            fprintf(stderr,"\nR5_PLL control=%x n=%u\n",c->control,c->transitions);
        return MEMTX_OK;
    }
#endif''')
        for signature,detail in [
                ('if(!sony_ccf_write(&s->ccf,address,size,(uint32_t)value))goto reject;', 'W'),
                ('if(!sony_ccf_read(&s->ccf,address,size,&result))goto reject;', 'R')]:
            if src.count(signature)!=1:raise ValueError('CCF version')
            src=src.replace(signature,signature.replace('goto reject;',
                 r'{fprintf(stderr,"\nR5_CCF_REJECT '+detail+r' address=%x\n",(unsigned)address);goto reject;}'))
        src=src.replace(r'R5_CCF_REJECT W address=%x\n",(unsigned)address);',
                         r'R5_CCF_REJECT W address=%x value=%x\n",(unsigned)address,(unsigned)value);')
        src=after(src,'s->link_status=sony_phy_calib_link_status(&s->calib);',
            r'''    static uint32_t last_link=~0u, last_lane=~0u;
    if(last_link!=s->link_status || last_lane!=s->lane_status) {
        last_link=s->link_status;last_lane=s->lane_status;
        fprintf(stderr,"\nR5_LINK_STATUS lane=%x link=%x dbi=%u rejected=%u\n",
                last_lane,last_link,s->dbi_accesses,s->rejected_accesses);
    }''')
        src=after(src,'PCIDevice *pdev=(bus==1 && slot==0 && fn==0)?s->peer:NULL;',
            r'''    static unsigned seen;
    if(pdev&&seen++<45)fprintf(stderr,"\nR5_LINK_CFG write=%d reg=%x n=%u\n",wr,(unsigned)reg,size);''')
    return src

def models(temp,cc,base):
    root=temp/'pci'
    root.mkdir()
    files=[]
    for f in FILES:
        if not f.startswith((BASE_DIR,ATU_DIR)) or not f.endswith(('.c','.h')):continue
        src=root/Path(f).name
        src.write_text(instrument(item(f).decode(),src.name))
        if src.suffix=='.c':files.append(src)
    if '-DR5_TRANSPORT' in cc:
        src=root/'message-peer.c'
        src.write_bytes((D.parent/'transport'/src.name).read_bytes())
        files.append(src)
    objects=[]
    for src in files:
        out=src.with_suffix('.o')
        args=list(cc)
        args[args.index(str(temp/'virt-r5.c'))]=str(src)
        for opt,filename in [('-o',out),('-MQ',out),('-MF',out.with_suffix('.d'))]:
            args[args.index(opt)+1]=str(filename)
        sp.run(args,cwd=base,check=True,stdout=sp.PIPE,stderr=sp.PIPE)
        objects.append(str(out))
    print('linked PCI device sources:',len(objects))
    return objects
