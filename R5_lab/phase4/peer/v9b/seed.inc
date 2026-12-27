/* SPDX-License-Identifier: GPL-2.0-only
 * Image dither control only. 752858 programs three pipelines. CAMHEAD
 * 259244, CAMNRS 2593f4, CAMLRC 2593a0, PFR 258ee0 and NADD 259308.
 * Seed and enable order varies by block. Do not coalesce adjacent
 * registers outside the pairs, synthesize random pixels, or raise IRQs.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t pair[2],base;
    bool reported;
} DitherB;
static MemTxResult seed_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    DitherB *s=o;
    if(n!=4 || (a&3) || a>=8)return MEMTX_ERROR;
    *v=s->pair[a/4];
    return MEMTX_OK;
}
static MemTxResult seed_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    DitherB *s=o;
    if(n!=4 || (a&3) || a>=8)return MEMTX_ERROR;
    s->pair[a/4]=v;
    if(!s->reported && s->pair[0] && s->pair[1]){
        fprintf(stderr,"R5CP9 dither pair=%x time=%"PRId64"\n",s->base,now9());
        s->reported=true;
    }
    return MEMTX_OK;
}
BUS9(seed_ops_b,seed_read_b,seed_write_b);
static void r5_seed_b(MachineState *m)
{
    /* CamHead pairs are integrated into front.inc. Keep each register
     * owned by exactly one device even if the board permits overlap. */
    static const uint32_t banks[]={0xf3830000,0xf3930000,0xf3c30000};
    static const uint16_t regs[]={0x7480,0x90d0,0xabe0,0xbbe4,0xbba4,0xaeb4};
    for(unsigned i=0;i<G_N_ELEMENTS(banks);i++)
            for(unsigned j=0;j<G_N_ELEMENTS(regs);j++){
                DitherB *s=g_new0(DitherB,1);
                s->base=banks[i]+regs[j];
                memory_region_init_io(&s->bar,OBJECT(m),&seed_ops_b,s,"r5-dither",8);
                memory_region_add_subregion(get_system_memory(),s->base,&s->bar);
            }
}
