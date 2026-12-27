/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 TPU/PWM. Addresses and accesses from bb9b9e..bb9cc0, 56158c
 * and a7317e. SCU lines consistent with A7C II BOOT-PERIPHERALS.md.
 * JogTpu (cd5ec0) programs mode 4 and reads a 16-bit counter via
 * 682860 -> bba420 -> bb9c06. A stationary encoder has no edges.
 * PWM still uses its internal clock. No timer IRQs are synthesized.
 */
typedef struct {
    MemoryRegion bar;
    uint16_t r[14];
    int64_t origin;
    unsigned index,starts;
    bool gated,held;
} TpuB;
typedef struct TpuBlockB TpuBlockB;
typedef struct { MemoryRegion bar; TpuBlockB *block; unsigned reg; } TpuGateB;
struct TpuBlockB {
    TpuB unit[6];
    TpuGateB gate[2];
    R5System9 *scu;
};
static uint32_t tpu_count_b(TpuB *s)
{
    if(!(s->r[11]&1) || s->gated || s->held)return s->r[5];
    if(s->r[1]==4)return s->r[5];
    /* Assumed 24 MHz input, provisional prescaler. +18 is the period
     * comparator for PWM. Other TPU modes require their own event model. */
    int64_t ns=now9()-s->origin;
    uint64_t ticks=(ns/1000)*24+((ns%1000)*24)/1000;
    unsigned limit=(s->r[0]&0x40)?s->r[6]+1:65536;
    return (s->r[5]+(ticks>>(s->r[0]&7)))%limit;
}
static MemTxResult tpu_gate_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    TpuGateB *g=o;
    return sys_read9(g->block->scu,g->reg+a,v,n,attrs);
}
static MemTxResult tpu_gate_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    TpuGateB *g=o;
    TpuBlockB *b=g->block;
    /* Let the original SRST4 owner handle the watchdog bit, as before. */
    MemTxResult result=sys_write9(b->scu,g->reg+a,v,n,attrs);
    if(result!=MEMTX_OK)return result;
    for(unsigned i=0;i<6;i++){
        TpuB *s=&b->unit[i];
        bool held=b->scu->reset[4]&(1u<<(20+i));
        bool gated=!(b->scu->clock[4]&(1u<<i));
        if(gated!=s->gated || held!=s->held){
            s->r[5]=tpu_count_b(s);
            s->origin=now9();
            if(held)memset(s->r,0,sizeof(s->r));
            s->gated=gated;
            s->held=held;
        }
    }
    return MEMTX_OK;
}
static MemTxResult tpu_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    TpuB *s=o;
    if(s->gated || s->held || (a&3) || (n!=2 && n!=4) || a>=0x38)return MEMTX_ERROR;
#ifdef CP_CONTACTS9
    if(a==0x14 && s->r[1]==4 && (s->r[11]&1) && s->index>=4){
        unsigned j=s->index-4;
        if(enc9[j]){
            s->r[5]=(uint16_t)(s->r[5]+enc9[j]);
            fprintf(stderr,"R5CP9 ENC unit=%u delta=%d count=%u time=%"PRId64"\n",
                    s->index,enc9[j],s->r[5],now9());
            enc9[j]=0;
        }
    }
#endif
    *v=a==0x14?tpu_count_b(s):s->r[a>>2];
    return MEMTX_OK;
}
static MemTxResult tpu_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    TpuB *s=o;
    if(s->gated || s->held || (a&3) || n!=2 || a>=0x38 || a==0x10)return MEMTX_ERROR;
    if(a==0x14 && (s->r[11]&1))return MEMTX_ERROR;
    if(a==0x2c || a==0x18 || a==4 || a==0){
        s->r[5]=tpu_count_b(s);
        s->origin=now9();
    }
    if(a==0x28)s->r[4]&=~(v&63);
    if(a==0xc || (a==0x2c && (v&1) && ++s->starts<=4))
        fprintf(stderr,"R5CP9 TPU%u reg=%x data=%x ctrl=%x top=%u cmp=%u time=%"PRId64"\n",
                s->index,(unsigned)a,(unsigned)v,s->r[0],s->r[6],s->r[7],now9());
    s->r[a>>2]=v;
    return MEMTX_OK;
}
BUS9(tpu_gate_ops_b,tpu_gate_read_b,tpu_gate_write_b);
static const MemoryRegionOps tpu_ops_b={
    .read_with_attrs=tpu_read_b,.write_with_attrs=tpu_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=2,.max_access_size=4},.impl={.min_access_size=2,.max_access_size=4}};
static void r5_tpu_b(MachineState *m,R5System9 *scu)
{
    TpuBlockB *b=g_new0(TpuBlockB,1);
    b->scu=scu;
    for(unsigned i=0;i<6;i++){
        TpuB *s=&b->unit[i];
        s->index=i;
        s->gated=true;
        memory_region_init_io(&s->bar,OBJECT(m),&tpu_ops_b,s,"r5-tpu",0x38);
        memory_region_add_subregion(get_system_memory(),0xf100b000+i*0x1000,&s->bar);
    }
    for(unsigned i=0;i<2;i++){
        TpuGateB *g=&b->gate[i];
        g->block=b;g->reg=i?0x340:0x40;
        memory_region_init_io(&g->bar,OBJECT(m),&tpu_gate_ops_b,g,"r5-tpu-gate",12);
        memory_region_add_subregion_overlap(get_system_memory(),0xf1388000+g->reg,&g->bar,1);
    }
}
