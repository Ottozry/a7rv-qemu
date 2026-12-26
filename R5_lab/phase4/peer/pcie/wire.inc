/* SPDX-License-Identifier: GPL-2.0-or-later
 * AP-only harness for ILCE-7RM5. All three devices live in QEMU.
 * No VFIO, real PCI bridge, host image or persistent flash storage.
 * Models in reference/a372.../pci are separately pinned A7C II sources. */
#ifdef R5_CARD
#include "limits8.h"
#endif
#include "hw/pci/pci_bridge.h"
static GICState *r5_dma_gic;
static PCIDevice *r5_record_peer;
static uint32_t r5_record_seq;
#ifdef R5_PANEL_DMA
void r5_panel_report(unsigned seq,uint64_t source,unsigned parts,size_t size,
                     bool good,unsigned result,unsigned entries,const uint8_t *rx);
void r5_panel_report(unsigned seq,uint64_t source,unsigned parts,size_t size,
                     bool good,unsigned result,unsigned entries,const uint8_t *rx){
    if(!r5_gfx||!r5_gfx->trace)return;
    g_autofree char *sha=good?g_compute_checksum_for_data(G_CHECKSUM_SHA256,rx,size):NULL;
    const char *path=g_getenv("R5_RAW_PATH");
#ifdef R5_LIRO_DISPLAY
    /* Only publish a complete 4.00 layer from its two original buffers.
     * Leave all composition, screen selection and glyphs to the guest. */
    bool layout=good && !parts && size==0x140000 &&
        (source==0x43b9a8000ULL || source==0x439c16000ULL) &&
        (ldl_le_p(rx)==0 || ldl_le_p(rx)==0x10000) && ldl_le_p(rx+4)==0x80 &&
        ldl_le_p(rx+8)==0x100 && ldl_le_p(rx+12)==0x96000 &&
        ldl_le_p(rx+16)==0x96100;
    g_autofree char *pixels=layout?g_compute_checksum_for_data(G_CHECKSUM_SHA256,rx+256,614400):NULL;
    if(!layout)path=NULL;
#ifdef R5_LIVE
    if(layout)r5_imaging_display(rx);
#endif
#endif
    bool published=false;
    if(path&&good){
        g_autofree char *tmp=g_strdup_printf("%s/.panel.new",path);
        g_autofree char *dst=g_strdup_printf("%s/panel.r5",path);
        FILE *f=fopen(tmp,"wb");
        if(f){
            size_t n=fwrite(rx,1,size,f);
            if(!fclose(f)&&n==size){
                published=!rename(tmp,dst);
#ifdef R5_LIRO_DISPLAY
                /* A Windows reader may transiently hold the old file. */
                for(int i=0;!published && i<5;i++){
                    g_usleep(1000);
                    published=!rename(tmp,dst);
                }
#endif
            }
        }
    }
    fprintf(r5_gfx->trace,"PANEL_DMA n=%u src=%"PRIx64" fragmented=%u bytes=%zu entries=%u result=%u match=%d published=%d sha256=%s\n",
        seq,source,parts,size,entries,result,good,published,sha?sha:"-");
#ifdef R5_LIRO_DISPLAY
    fprintf(r5_gfx->trace,"LAYER n=%u valid=%d serial=%u last_draw=%d sha256=%s\n",
        seq,layout,layout?ldl_le_p(rx+32):0,layout&&!strcmp(pixels,r5_gfx->cm.last),pixels?pixels:"-");
#endif
}
#endif
/* Virtual transport status for the guest-side CP model only. The PCI
 * driver has no special knowledge of this register. cfg 0xe0 is beyond
 * this test endpoint's PCIe capability. Explicitly reserve these four
 * bytes as read-only. Issue a new ticket on every read4 doorbell, even
 * when the transaction is rejected. */
void r5_record_event(bool good);
void r5_record_event(bool good) {
    if (!r5_record_peer)return;
    r5_record_seq=(r5_record_seq+1)&0x7fff;
    pci_set_long(r5_record_peer->config+0xe0,
                 0x72560000u | (r5_record_seq<<1) | (good?1u:0u));
}
void r5_dma_route_info(void);
void r5_dma_route_info(void) {
#ifdef R5_PANEL_DMA
    static unsigned count;
    if(++count>65 && count%256)return;
#endif
    GICState *s=r5_dma_gic;
    if(!s||s->num_irq<=198)return;
    const gic_irq_state *irq=&s->irq_state[198];
    fprintf(stderr,"\nR5_LINK_IRQ enabled=%x target=%x edge=%x pending=%x active=%x level=%x\n",
            irq->enabled,s->irq_target[198],irq->edge_trigger,irq->pending,irq->active,irq->level);
}
#ifdef R5_DDRC
#include "ddrc.inc"
#endif
#ifdef R5_USB_OFFLINE
#include "offline-usb.inc"
#endif
#ifdef R5_TRANSPORT
#include "message-wire.inc"
#endif
static void r5_pcie_wire(VirtMachineState *vms, MemoryRegion *sysmem)
{
#ifdef R5_USB_OFFLINE
    r5_usb_wire(OBJECT(vms),sysmem);
#endif
#ifdef R5_DDRC
    r5_ddr_wire(OBJECT(vms),sysmem);
#endif
    r5_dma_gic=ARM_GIC_COMMON(vms->gic);
    static const hwaddr addr[] = {
        0xf1388000,0xf1388300,0xf11e0380,0xf1160380,
        0xf11a0380,0xf1220380,0xf1120380,
         0xf11c0000,0xf11e0384,0xf7000000,0x602000000ULL,
         0xdffc0000,0xdffd0000
    };
    PCIDevice *rp = pci_new(PCI_DEVFN(1,0),"pcie-root-port");
    PCIDevice *ep = pci_new(PCI_DEVFN(0,0),"a7c2-test-pcie-peer");
    DeviceState *dma = qdev_new("sony-virtual-pcidma");
    DeviceState *phy = qdev_new("a7c2-test-scu-phy-init");
    DeviceState *atu = qdev_new("sony-virtual-atu");
    MemoryRegion *ram = g_new0(MemoryRegion,1);
    MemoryRegion *bars = g_new0(MemoryRegion,1);
    qdev_prop_set_uint8(DEVICE(rp), "chassis", 1);
    qdev_prop_set_uint16(DEVICE(rp), "slot", 1);
#ifdef R5_STATION
    /* This DT host exposes memory space only and has no I/O BARs. */
    object_property_set_uint(OBJECT(rp),"io-reserve",0,&error_fatal);
#endif
    object_property_set_str(OBJECT(rp),"x-speed","8",&error_fatal);
    object_property_set_str(OBJECT(rp),"x-width","4",&error_fatal);
    pci_realize_and_unref(rp,vms->bus,&error_fatal);
    object_property_add_child(OBJECT(vms),"r5-peer",OBJECT(ep));
    memory_region_init_ram(ram,OBJECT(ep),"r5-peer-ram",16*MiB,&error_fatal);
    object_property_set_link(OBJECT(ep),"memory",OBJECT(ram),&error_fatal);
    pci_realize_and_unref(ep,pci_bridge_get_sec_bus(PCI_BRIDGE(rp)),&error_fatal);

    /* The AP uses unrolled iATU regions. Keep the configuration regions
       at 0xdffc0000 and 0xdffd0000 above the outbound memory aperture. */
    object_property_add_child(OBJECT(vms),"r5-atu",OBJECT(atu));
    object_property_set_link(OBJECT(atu),"pci-memory",
                             OBJECT(vms->bus->address_space_mem),&error_fatal);
    sysbus_realize_and_unref(SYS_BUS_DEVICE(atu),&error_fatal);
    memory_region_add_subregion_overlap(sysmem,0xf7300000,
                                    sysbus_mmio_get_region(SYS_BUS_DEVICE(atu),0),6);
    memory_region_add_subregion_overlap(sysmem,0xc0000000,
                                    sysbus_mmio_get_region(SYS_BUS_DEVICE(atu),1),2);
    /* Map exactly the DT host bridge memory range. The root-port MSI-X
       area is allocated at dffe0000 inside the wider iATU aperture. */
    memory_region_init_alias(bars,OBJECT(vms),"r5-host-bars",
                             vms->bus->address_space_mem,0xdffe0000,32*MiB);
    memory_region_add_subregion_overlap(sysmem,0xdffe0000,bars,5);

    object_property_add_child(OBJECT(vms),"r5-edma",OBJECT(dma));
    object_property_set_link(OBJECT(dma),"local-memory",OBJECT(sysmem),&error_fatal);
    object_property_set_link(OBJECT(dma),"pci-memory",
                             OBJECT(vms->bus->address_space_mem),&error_fatal);
    const char *source=g_getenv("R5_PEER_SOURCE");
    if (source) {
        /* This is in the PCI domain ONLY. AP physical memory at the same
         * address retains its independent driver-managed settings.
         * Fixed UC2 record length from this model's actual channel 4. */
        g_autofree gchar *data=NULL;
        gsize len=0;
        if(!g_file_get_contents(source,&data,&len,NULL) || len!=0x243375) {
            error_report("R5 missing UC2 data");
            exit(1);
        }
        g_autofree gchar *sha=g_compute_checksum_for_data(G_CHECKSUM_SHA256,
                                                     (guint8 *)data,len);
        if(strcmp(sha,"0fa2005692fdc7ca76f5148696efca30559b7043f568412b9c1cec971753f335")) {
            error_report("R5 wrong UC2 data");
            exit(1);
        }
        MemoryRegion *record=g_new0(MemoryRegion,1);
        memory_region_init_rom(record,OBJECT(ep),"r5-volatile-cp-settings",
                               0x154375,&error_fatal);
        memcpy(memory_region_get_ram_ptr(record),data+0xef000,0x154375);
        memory_region_add_subregion(vms->bus->address_space_mem,0x404000000ULL,record);
#ifdef R5_CARD
        /* One complete compressed SDF lease. The backup ROM and
           LIRO readback remain independently bounded at their own sizes. */
        qdev_prop_set_uint64(dma,"max-bytes",JPEG_CAP8);
#else
        qdev_prop_set_uint64(dma,"max-bytes",0x154375);
#endif
        if(pci_get_long(ep->used+0xe0)||pci_get_long(ep->w1cmask+0xe0)||
           pci_get_long(ep->config+0xe0)) {
            error_report("R5 diagnostic status slot not vacant");
            exit(1);
        }
        pci_set_long(ep->wmask+0xe0,0);
        pci_set_long(ep->used+0xe0,0xffffffffU);
        r5_record_peer=ep;
        pci_set_long(ep->config+0xe0,0x72560000u);
        fprintf(stderr,"\nR5_LINK_ROM length=1393525 domain=pci writable=0 persistent=0\n");
    }
#ifdef R5_TRANSPORT
    /* The first QEMU instance only exports an empty DTB, before the board
       has selected a record or display. Wire the rings for the boot VM. */
    if(source)r5_link_connect(vms,sysmem,ep);
#endif
    sysbus_realize_and_unref(SYS_BUS_DEVICE(dma),&error_fatal);
    memory_region_add_subregion_overlap(sysmem,0xf7380000,
                                       sysbus_mmio_get_region(SYS_BUS_DEVICE(dma),0),2);
    sysbus_connect_irq(SYS_BUS_DEVICE(dma),0,qdev_get_gpio_in(vms->gic,166));

    object_property_add_child(OBJECT(vms),"r5-phy",OBJECT(phy));
    object_property_set_link(OBJECT(phy),"port",OBJECT(rp),&error_fatal);
    object_property_set_link(OBJECT(phy),"peer",OBJECT(ep),&error_fatal);
    sysbus_realize_and_unref(SYS_BUS_DEVICE(phy),&error_fatal);
    for(unsigned i=0;i<ARRAY_SIZE(addr);i++){
        memory_region_add_subregion_overlap(sysmem,addr[i],
            sysbus_mmio_get_region(SYS_BUS_DEVICE(phy),i), i<7?4:i==9?1:5);
    }
    fprintf(stderr,"\nR5_LINK virtual_bar=16777216 dma=f7380000 spi=166 storage=none\n");
}
