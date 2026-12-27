/* SPDX-License-Identifier: GPL-2.0-only
 * Local capture statistics fields accessed by 758a9a..758b9e. Only
 * configuration readback; no statistics without a frame source.
 */
typedef struct {MemoryRegion bar;uint32_t r[53];} StatsB;
static bool stats_slot_b(hwaddr a)
{
    return !(a&3) && (a<=0x18 || (a>=0x44 && a<=0x58) || (a>=0xbc && a<=0xd0));
}
static MemTxResult stats_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    StatsB *s=o;
    if(n!=4 || !stats_slot_b(a))return MEMTX_ERROR;
    *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult stats_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    StatsB *s=o;
    if(n!=4 || !stats_slot_b(a) || (a>=0x44 && a<=0x58))return MEMTX_ERROR;
    if(a==0)v&=1u<<16;
    if(a==0xbc || a==0xc0)v&=1;
    if(a>=0xc4 && a<0xd0)v&=0x3ff;
    if(a==0xd0)v&=0xffff;
    s->r[a/4]=v;
    return MEMTX_OK;
}
BUS9(stats_ops_b,stats_read_b,stats_write_b);
static void r5_stats_b(MachineState *m)
{
    static const uint32_t banks[]={0xf383ae00,0xf393ae00,0xf3c3ae00};
    for(unsigned i=0;i<G_N_ELEMENTS(banks);i++){
        StatsB *s=g_new0(StatsB,1);
        memory_region_init_io(&s->bar,OBJECT(m),&stats_ops_b,s,"r5-stats",sizeof s->r);
        /* Preserve the more specific PFR dither pair at +b4/+b8. */
        memory_region_add_subregion_overlap(get_system_memory(),banks[i],&s->bar,-1);
    }
}
