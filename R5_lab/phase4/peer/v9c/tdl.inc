/* SPDX-License-Identifier: GPL-2.0-only
 * TDL controls. b6f248 + 523a6c: five instances, two lanes each.
 * Their data channels are selected independently via the table at 1115490.
 * 523bf4 sets mode and parameters. b6f54e and b6f5d4 sequence the lanes.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t reg[30];
    unsigned index;
} TdlB;
static bool tdl_offset_b(hwaddr a)
{ return !(a&3) && a<=0x74 && a!=0xc && a!=0x1c && a!=0x2c && a!=0x40 && a!=0x50; }
static MemTxResult tdl_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    TdlB *s=o;
    if(n!=4 || !tdl_offset_b(a))return MEMTX_ERROR;
    *v=s->reg[a>>2];
    return MEMTX_OK;
}
static MemTxResult tdl_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    TdlB *s=o;
    if(n!=4 || !tdl_offset_b(a))return MEMTX_ERROR;
    if(a==4)fprintf(stderr,"R5CP9 TDL unit=%u mode=%x time=%"PRId64"\n",
                    s->index,(unsigned)v,now9());
    if(s->index!=4 && (a==0x14 || a==0x24) && (v&1)){
        fprintf(stderr,"R5CP9 TDL transfer pending unit=%u lane=%u time=%"PRId64"\n",
                s->index,(unsigned)((a>>4)-1),now9());
        return MEMTX_ERROR;
    }
    if(a==0x10 || a==0x20 || a==0x18 || a==0x28)v&=1;
    s->reg[a>>2]=v;
    return MEMTX_OK;
}
static const MemoryRegionOps tdl_ops_b={
    .read_with_attrs=tdl_read_b,.write_with_attrs=tdl_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4}};
static void r5_tdl_b(MachineState *m)
{
    static const uint32_t base[]={0xf3a2e000,0xf3a2f000,0xf3a58000,0xf40a0000,0xf3c80000};
    for(unsigned i=0;i<G_N_ELEMENTS(base);++i){
        TdlB *s=g_new0(TdlB,1);
        s->index=i;
        if(i==4)tdl_live_b=s->reg;
        memory_region_init_io(&s->bar,OBJECT(m),&tdl_ops_b,s,"r5-tdl",sizeof(s->reg));
        memory_region_add_subregion(get_system_memory(),base[i]+0x800,&s->bar);
    }
}
