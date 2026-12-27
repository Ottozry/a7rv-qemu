/* SPDX-License-Identifier: GPL-2.0-only
 * The three CP port field sets are independent of the downstream
 * channel pages (ports.inc). b2a2be / b2a3a4 / b2a596. No DMA completion.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t masks[4096],data[4096];
} ChannelB;
static MemTxResult ch_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    ChannelB *s=o;
    if(n!=4 || (a&3) || !s->masks[a/4])return MEMTX_ERROR;
    *v=s->data[a/4];
    return MEMTX_OK;
}
static MemTxResult ch_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    ChannelB *s=o;
    if(n!=4 || (a&3) || !s->masks[a/4] || (v&~s->masks[a/4])){
        fprintf(stderr,"R5CP9 channel unsupported offset=%x v=%x\n",(unsigned)a,(unsigned)v);
        return MEMTX_ERROR;
    }
    s->data[a/4]=v;
    return MEMTX_OK;
}
BUS9(ch_ops_b,ch_read_b,ch_write_b);
/* b2b108 / b2b1b8 bound the index to 13. b2a550 and b2a562
 * sample or toggle bit zero with a 16-byte stride. */
typedef struct {
    MemoryRegion bar;
    uint32_t gate[13];
} ChannelGateB;
static MemTxResult gate_rd_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    ChannelGateB *s=o;
    if(n!=4 || (a&15) || a>=16*G_N_ELEMENTS(s->gate))return MEMTX_ERROR;
    *v=s->gate[a/16];
    return MEMTX_OK;
}
static MemTxResult gate_wr_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    ChannelGateB *s=o;
    if(n!=4 || (a&15) || a>=16*G_N_ELEMENTS(s->gate) || v>1)return MEMTX_ERROR;
    s->gate[a/16]=v;
    fprintf(stderr,"R5CP9 image gate index=%u v=%u time=%"PRId64"\n",
            (unsigned)a/16,(unsigned)v,now9());
    return MEMTX_OK;
}
BUS9(gate_ops_b,gate_rd_b,gate_wr_b);
static void r5_channel_b(MachineState *m)
{
    ChannelGateB *g=g_new0(ChannelGateB,1);
    memory_region_init_io(&g->bar,OBJECT(m),&gate_ops_b,g,"r5-image-gates",16*G_N_ELEMENTS(g->gate));
    memory_region_add_subregion(get_system_memory(),0xf300b000,&g->bar);
    ChannelB *s=g_new0(ChannelB,1);
    static const uint32_t fields[3]={0xffffff77,0xcfffff3f,0x80000000};
    for(unsigned i=0;i<G_N_ELEMENTS(media_offsets_b);i++)
        s->masks[media_offsets_b[i]/4]=fields[i/253];
    memory_region_init_io(&s->bar,OBJECT(m),&ch_ops_b,s,"r5-channel",sizeof s->data);
    memory_region_add_subregion(get_system_memory(),0xf3000000,&s->bar);
}
