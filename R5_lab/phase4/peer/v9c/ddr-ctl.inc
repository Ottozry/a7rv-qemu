/* SPDX-License-Identifier: GPL-2.0-only
 * Two memory-controller configuration bits used by MEMMGR_CP.
 * bcc854..bcc8a2 clears bit 8 for 00920231 and sets it for 00920232.
 * No other registers, timing, or memory contents are inferred here.
 */
typedef struct {
    MemoryRegion bar;
    unsigned bank;
    uint32_t config;
} MemPortC;
static MemTxResult memport_read_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    MemPortC *p=o;
    if(a || n!=4)return MEMTX_ERROR;
    *v=p->config;
    return MEMTX_OK;
}
static MemTxResult memport_write_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    MemPortC *p=o;
    if(a || n!=4 || (v&~UINT64_C(0x100)))return MEMTX_ERROR;
    p->config=v;
    fprintf(stderr,"R5CP9 MEMORY bank=%u config=%x time=%"PRId64"\n",
            p->bank,p->config,now9());
    return MEMTX_OK;
}
BUS9(memport_ops_c,memport_read_c,memport_write_c);
static void memports_c(MachineState *m)
{
    for(unsigned bank=0;bank<=1;bank++){
        MemPortC *p=g_new0(MemPortC,1);
        p->bank=bank;
        memory_region_init_io(&p->bar,OBJECT(m),&memport_ops_c,p,"cp-memctl-cfg",4);
        memory_region_add_subregion(get_system_memory(),0xf105c0dc+4096*bank,&p->bar);
    }
}
