/* SPDX-License-Identifier: GPL-2.0-only
 * Private, non-hotpluggable virtual endpoint. Use only normal exported
 * kernel PCI APIs. No test pattern, and no writes to the settings bank.
 */
extern void *pci_find_bus(int, int);
extern void *pci_get_domain_bus_and_slot(int, unsigned, unsigned);
extern int pci_bus_read_config_dword(void *, unsigned, int, u32 *);
extern int pci_enable_device(void *);
extern void pci_dev_put(void *);
extern void pci_set_master(void *);
extern void pcidma_connect(u32, u32);
static void *r5_settings_bus;
static struct r5_reader r5_settings_reader;
static u32 r5_peer_ticket(void) {
    u32 word=0;
    if(!r5_settings_bus ||
       pci_bus_read_config_dword(r5_settings_bus,0,0xe0,&word))return 0;
    return word;
}
static int r5_pci_start(void) {
    u32 id=0,bar=0,word=0;
    void *bus=pci_find_bus(0,1);
    if (!bus || pci_bus_read_config_dword(bus,0,0,&id) || id!=0x00051b36 ||
        pci_bus_read_config_dword(bus,0,16,&bar) || bar!=0xe0000000 ||
        pci_bus_read_config_dword(bus,0,0xe0,&word) || word!=R5_RECORD_INITIAL)
        return -19;
    void *test=pci_get_domain_bus_and_slot(0,1,0);
    if(!test)return -19;
    int rc=pci_enable_device(test);
    if(!rc)pci_set_master(test);
    pci_dev_put(test);
    if(rc)return rc;
    pcidma_connect(0,1);
    r5_settings_bus=bus;
    printk("\0016R5_ROM_READY id=%x bar=%x ticket=%x\n",id,bar,word);
    return 0;
}
