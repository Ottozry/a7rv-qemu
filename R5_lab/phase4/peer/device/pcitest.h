/* SPDX-License-Identifier: GPL-2.0-only
 * 7RM5 4.00, experimental isolated board only. Never probe for any real
 * device. Exercise the normal exported async DMA API against a RAM BAR.
 * Request layout based on the pinned α7C II pcidma-client/client.c.
 */
extern void *pci_find_bus(int, int);
extern void *pci_get_domain_bus_and_slot(int, unsigned, unsigned);
extern int pci_bus_read_config_dword(void *, unsigned, int, u32 *);
extern int pci_enable_device(void *);
extern void pci_dev_put(void *);
extern void pci_set_master(void *);
extern void pcidma_connect(u32, u32);
extern int pcidma_transfer_async(void *);
extern u64 get_zeroed_page(u64);
extern void free_pages(u64, unsigned);
extern u64 arch_va_to_phys(void *);
extern void msleep(u32);
struct r5_dma_job {
    u8 controller,channel,direction,reserved;
    u32 bytes;
    u64 source,dest;
    void (*complete)(int,u64);
    u64 cookie;
    u64 pad[3];
};
_Static_assert(sizeof(struct r5_dma_job)==64,"4.9.337 PCIDMA ABI");
static int r5_dma_rc;
static u64 r5_dma_cookie;
static void r5_dma_done(int rc, u64 cookie) {
    r5_dma_rc=rc;
    __atomic_store_n(&r5_dma_cookie,cookie,__ATOMIC_RELEASE);
}
static int r5_dma_prove(void) {
    u32 id=0,bar=0;
    void *bus=pci_find_bus(0,1);
    if (!bus || pci_bus_read_config_dword(bus,0,0,&id) || id!=0x00051b36 ||
        pci_bus_read_config_dword(bus,0,16,&bar) || bar!=0xe0000000)
        return -19;
    void *test=pci_get_domain_bus_and_slot(0,1,0);
    if(!test)return -19;
    int rc=pci_enable_device(test);
    if(!rc)pci_set_master(test);
    pci_dev_put(test);
    if(rc)return rc;
    u8 *p=(u8 *)get_zeroed_page(0x24000c0UL);
    if(!p)return -12;
    pcidma_connect(0,1);
    /* Isolated tail of the 16 MiB PCI test BAR, outside the CP window. */
    u64 peer=(u64)bar+0xfff000;
    printk("\0016R5_PCITEST connect id=%x bar=%x offset=fff000\n",id,bar);
    struct r5_dma_job *job=(void *)p;
    u8 *a=p+512,*b=p+1024;
    for(u32 i=0;i<512;i++)a[i]=(u8)(3+19*i+(i>>8));
    for(u32 step=0;step<2;step++) {
        u64 marker=0x72560001UL+step;
        *job=(struct r5_dma_job){.direction=1-step,.bytes=512,
                 .source=step?peer:arch_va_to_phys(a),.dest=step?arch_va_to_phys(b):peer,
                 .complete=r5_dma_done,.cookie=marker};
        rc=pcidma_transfer_async(job);
        if(rc)break;
        u32 tries=0;
        while(__atomic_load_n(&r5_dma_cookie,__ATOMIC_ACQUIRE)!=marker && tries++<150)
            msleep(1);
        /* Keep page and callback mapped if the device has not completed. */
        if(__atomic_load_n(&r5_dma_cookie,__ATOMIC_ACQUIRE)!=marker)return -110;
        rc=r5_dma_rc;
        printk("\0016R5_PCITEST step=%u callback=%lx rc=%d bytes=512\n",step,marker,rc);
        if(rc)break;
    }
    if(!rc)for(u32 i=0;i<512;i++){
        if(a[i]!=(u8)(3+19*i+(i>>8)) || a[i]!=b[i]){rc=-5;break;}
    }
    free_pages((u64)p,0);
    return rc;
}
