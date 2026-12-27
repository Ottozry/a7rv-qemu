/* SPDX-License-Identifier: GPL-2.0-only */
#define R5_PAIR_AP 1
#include "wire9.inc"
typedef struct {
    MemoryRegion regs[2], remote, high, cp_axi;
    uint32_t bank[2][4];
} LinesAP9;
static uint32_t *slot_ap9(LinesAP9 *s,unsigned bank,hwaddr a)
{
    switch(a&0xff0){
    case 0:return &s->bank[bank][0];
    case 0x20:return &s->bank[bank][1];
    case 0x30:return &s->bank[bank][2];
    case 0x40:return &s->bank[bank][3];
    default:return NULL;
    }
}
static LinesAP9 ap9;
static MemTxResult pin_ap_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    unsigned bank=GPOINTER_TO_UINT(o);
    if(n!=4 || (a&15))return MEMTX_ERROR;
    if(a==0x10){
        if(!bank){
            uint32_t level=r5_pad?r5_gpio_sense(r5_pad,0,4):0;
            *v=(level&~24u)|((wire9.known&wire9.levels&1)<<4)|
                ((wire9.known&wire9.levels&2)<<2);
        }else *v=ap9.bank[bank][0]&ap9.bank[bank][3];
        return MEMTX_OK;
    }
    uint32_t *r=slot_ap9(&ap9,bank,a);
    if(!r)return MEMTX_ERROR;
    *v=*r;return MEMTX_OK;
}
static MemTxResult pin_ap_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    unsigned bank=GPOINTER_TO_UINT(o);
    uint32_t *r=slot_ap9(&ap9,bank,a);
    if(!r || n!=4)return MEMTX_ERROR;
    switch(a&15){
    case 0:*r=v;break;
    case 4:*r|=v;break;
    case 8:*r&=~v;break;
    default:return MEMTX_ERROR;
    }
    update9(&wire9);
    send9(&wire9);
    return MEMTX_OK;
}
static const MemoryRegionOps ap_ops9={
    .read_with_attrs=pin_ap_read9,.write_with_attrs=pin_ap_write9,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
};
/* Tap full PCI writes to the two LIRO destination slots observed in B59.
 * Capture the bytes actually sent across the bus. No geometry conversion,
 * synthesized content, flags in guest memory or service acknowledgements.
 * Neither a stale buffer nor a partial transfer can complete a frame. */
static void layer9(uint64_t addr,const void *bytes,size_t n)
{
    const uint64_t start=0x83d000000ULL;
    enum { extent=0x140000 };
    static unsigned seq;
    static struct {
        size_t pos;
        uint8_t *data;
    } tap[2];
    if(addr<start || addr>=start+2*extent)return;
    unsigned slot=(addr-start)/extent;
    uint64_t base=start+slot*extent;
    size_t off=addr-base;
    if(!off)tap[slot].pos=0;
    if(off!=tap[slot].pos || !n || n>extent-off){tap[slot].pos=0;return;}
    if(!tap[slot].data)tap[slot].data=g_malloc(extent);
    uint8_t *d=tap[slot].data;
    memcpy(d+off,bytes,n);
    tap[slot].pos+=n;
    if(tap[slot].pos!=extent)return;
    tap[slot].pos=0;
    bool valid=(ldl_le_p(d)==0 || ldl_le_p(d)==0x10000) && ldl_le_p(d+4)==0x80 &&
               ldl_le_p(d+8)==0x100 && ldl_le_p(d+12)==0x96000 && ldl_le_p(d+16)==0x96100;
    if(!valid)return;
    const char *path=g_getenv("R5_RAW_PATH");
    if(!path)return;
    g_autofree char *sha=g_compute_checksum_for_data(G_CHECKSUM_SHA256,d+256,614400);
    g_autofree char *tmp=g_strdup_printf("%s/.dma.new",path);
    g_autofree char *dst=g_strdup_printf("%s/dma.r5",path);
    FILE *f=fopen(tmp,"wb");
    bool saved=false;
    if(f){
        size_t sent=fwrite(d,1,extent,f);
        saved=!fclose(f) && sent==extent && !rename(tmp,dst);
    }
    fprintf(stderr,"R5_LAYER9 t=%"PRId64" n=%u addr=%"PRIx64" serial=%u saved=%d sha256=%s\n",
            g_get_monotonic_time(),++seq,base,ldl_le_p(d+32),saved,sha);
}
void r5_pci_sample9(bool write,uint64_t addr,const void *bytes,size_t n);
void r5_pci_sample9(bool write,uint64_t addr,const void *bytes,size_t n)
{
    if(write)layer9(addr,bytes,n);
    if(addr<0x80000000ULL || (addr>=0x400000000ULL && addr<0x480000000ULL) ||
       (addr>=0x800000000ULL && addr<0x880000000ULL))
        trace9(write,addr,bytes,n);
}
static void ap_join9(VirtMachineState *vms,MemoryRegion *sysmem)
{
    for(unsigned i=0;i<2;i++){
        memcpy(ap9.bank[i],ap_reset9[17+i],sizeof ap9.bank[i]);
        wire9.dir[i]=&ap9.bank[0][0];wire9.inen[i]=&ap9.bank[0][1];
        memory_region_init_io(&ap9.regs[i],OBJECT(vms),&ap_ops9,GUINT_TO_POINTER(i),
                              i?"r5-ap18":"r5-ap17",0x50);
        memory_region_add_subregion_overlap(sysmem,0xf102e000+i*4096,&ap9.regs[i],8);
    }
    wire9.odir=&ap9.bank[1][0];wire9.mux=&ap9.bank[1][2];wire9.out=&ap9.bank[1][3];
    init_wire9(vms->gic);
    /* PCI-domain windows only. CPU addresses at 0x4... remain AP memory. */
    memory_region_init_ram_ptr(&ap9.remote,OBJECT(vms),"r5-cp-ddr-pci",2*GiB,wire9.peer);
    memory_region_init_alias(&ap9.high,OBJECT(vms),"r5-cp-ddr-hi",&ap9.remote,0,2*GiB);
    memory_region_add_subregion_overlap(vms->bus->address_space_mem,0,&ap9.remote,-1);
    memory_region_add_subregion_overlap(vms->bus->address_space_mem,0x400000000ULL,&ap9.high,-1);
    /* Unlike the old peer stub, the 4.00 CP reports buffer handles
     * in its own 0x8_00000000 AXI aperture (CP descriptor cace80). */
    memory_region_init_alias(&ap9.cp_axi,OBJECT(vms),"r5-cp-ddr-axi",&ap9.remote,0,2*GiB);
    memory_region_add_subregion_overlap(vms->bus->address_space_mem,0x800000000ULL,&ap9.cp_axi,-1);
}
