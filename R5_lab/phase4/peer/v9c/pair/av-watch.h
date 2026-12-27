/* SPDX-License-Identifier: GPL-2.0-or-later
 * Observe LIRO task execution on the AP. No register or memory writes. */
#define AVBASE9 UINT64_C(0xffffffc001000000)
#define AVTEXT9 0x305000
static FILE *avout;
static uint32_t avhits[AVTEXT9/4], avio[AVTEXT9/4];
static unsigned avlines;
static void av_block(unsigned c,void *opaque)
{
    unsigned off=GPOINTER_TO_UINT(opaque);
    uint32_t n=__atomic_add_fetch(&avhits[off>>2],1,__ATOMIC_RELAXED);
    bool media=off==0x303f3c || off==0x304080 || off==0x30408c ||
                off==0x3040a0 || off==0x3048b8 || off==0x2fb424 || off==0x2f8a10;
    if(n>1 && !(media && n<=128) && ((n&(n-1)) || n<2048))return;
    if(!media && __atomic_add_fetch(&avlines,1,__ATOMIC_RELAXED)>120000)return;
    fprintf(avout,"%"PRId64" %u B %x %u\n",g_get_monotonic_time(),c,off,n);
}
static void av_memory(unsigned c,qemu_plugin_meminfo_t mi,uint64_t va,void *opaque)
{
    unsigned off=GPOINTER_TO_UINT(opaque);
    struct qemu_plugin_hwaddr *h=qemu_plugin_get_hwaddr(mi,va);
    uint64_t pa=h?qemu_plugin_hwaddr_phys_addr(h):va;
    if(pa>=0x400000000ull && pa<0x600000000ull)return;
    if(pa>=0x40000000ull && pa<0xf0000000ull)return;
    unsigned n=__atomic_add_fetch(&avio[off>>2],1,__ATOMIC_RELAXED);
    if(n>128 && (n&(n-1)))return;
    qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
    unsigned z=qemu_plugin_mem_size_shift(mi);
    uint64_t d=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:m.data.u64;
    fprintf(avout,"%"PRId64" %u %c %x %u %"PRIx64" %u %"PRIx64" %"PRIx64"\n",
      g_get_monotonic_time(),c,qemu_plugin_mem_is_store(mi)?'W':'R',off,n,pa,1u<<z,d,va);
}
static void av_translate(struct qemu_plugin_tb *b)
{
    uint64_t off=qemu_plugin_tb_vaddr(b)-AVBASE9;
    if(off>=AVTEXT9)return;
    qemu_plugin_register_vcpu_tb_exec_cb(b,av_block,QEMU_PLUGIN_CB_NO_REGS,GUINT_TO_POINTER((unsigned)off));
    for(unsigned i=0;i<qemu_plugin_tb_n_insns(b);i++){
        struct qemu_plugin_insn *p=qemu_plugin_tb_get_insn(b,i);
        uint64_t a=qemu_plugin_insn_vaddr(p)-AVBASE9;
        if(a<AVTEXT9)
            qemu_plugin_register_vcpu_mem_cb(p,av_memory,QEMU_PLUGIN_CB_NO_REGS,
                 QEMU_PLUGIN_MEM_RW,GUINT_TO_POINTER((unsigned)a));
    }
}
