/* SPDX-License-Identifier: GPL-2.0-only
 * ILCE-7RM5 CP, +554c8e, +bb3c90..bb410c, GIC 452/453 at e757cc.
 * Inputs are open pull-ups. No OS message handling and no button synthesis.
 */
typedef struct AnalogB AnalogB;
typedef struct {
    AnalogB *block;
    QEMUTimer *timer;
    qemu_irq irq;
    uint16_t conf[21],samples[12],mask;
    unsigned id,starts,acks;
    bool busy,done;
} AdcB;
struct AnalogB {
    R5System9 *scu;
    MemoryRegion reset,ports;
    uint32_t held;
    AdcB adc[2];
};
static bool adc_live_b(AdcB *a)
{
    return !(a->block->held&(1u<<(20+a->id))) &&
           (a->block->scu->clock[6]&(1u<<(21+a->id)));
}
static void adc_line_b(AdcB *a)
{
    qemu_set_irq(a->irq,a->done && (a->conf[3]&256) && adc_live_b(a));
}
static void adc_complete_b(void *o)
{
    AdcB *a=o;
    if(!adc_live_b(a) || !a->busy)return;
    for(unsigned i=0;i<12;i++)if(a->mask&(1u<<i)){
        a->samples[i]=1023;
#ifdef CP_CONTACTS9
        /* Passive selector ladders. Factory BK4 0x15d514, rows 1,6,10.
         * Both shooting detents are in the [440,599] divider band
         * on disjoint ADC inputs. Leave the other contact open. */
        unsigned ch=12*a->id+i;
        if(ch==11)a->samples[i]=512;
        if(ch==(plug9.mode==5?17:16))a->samples[i]=519;
#endif
    }
#ifdef CP_CONTACTS9
    if(a->id==1 && (a->mask&0x30)==0x30){
        static unsigned prev;
        unsigned pair=(a->samples[4]<<16)|a->samples[5];
        if(pair!=prev){
            fprintf(stderr,"R5CP9 DIAL adc16=%u adc17=%u host_us=%"PRId64" time=%"PRId64"\n",
                    a->samples[4],a->samples[5],g_get_monotonic_time(),now9());
            prev=pair;
        }
    }
#endif
    a->busy=false;a->done=true;
    adc_line_b(a);
    if(a->starts<=2)fprintf(stderr,"R5CP9 ADC unit=%u complete=%u ports=%x irq=%u time=%"PRId64"\n",
                         a->id,a->starts,a->mask,452+a->id,now9());
}
static MemTxResult reset_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    AnalogB *b=o;
    if(n!=4 || (a&3) || a>8)return MEMTX_ERROR;
    *v=b->held;
    return MEMTX_OK;
}
static MemTxResult reset_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    AnalogB *b=o;
    /* Reset bit table e661b8, entries 62..80. */
    if(n!=4 || (v&~0xf0fffbULL))return MEMTX_ERROR;
    uint32_t old=b->held;
    switch(a){
    case 0:b->held=v;break;
    case 4:b->held|=v;break;
    case 8:b->held&=~v;break;
    default:return MEMTX_ERROR;
    }
    for(unsigned i=0;i<2;i++)if((b->held&~old)&(1u<<(20+i))){
        AdcB *d=&b->adc[i];
        timer_del(d->timer);
        memset(d->conf,0,sizeof d->conf);
        memset(d->samples,0,sizeof d->samples);
        d->busy=d->done=false;d->mask=0;
        adc_line_b(d);
    }
    return MEMTX_OK;
}
static MemTxResult adc_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    AdcB *d=&((AnalogB *)o)->adc[a>>12];
    unsigned off=a&4095;
    if(!adc_live_b(d) || (off&3) || off>0x50 || n!=2)return MEMTX_ERROR;
    if(off==12)*v=d->conf[3]|d->done;
    else if(off==16)*v=d->busy;
    else if(off>=20 && off<68)*v=d->samples[(off-20)/4];
    else *v=d->conf[off/4];
    return MEMTX_OK;
}
static MemTxResult adc_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    AdcB *d=&((AnalogB *)o)->adc[a>>12];
    unsigned off=a&4095;
    if(!adc_live_b(d) || (off&3) || off>0x50 || n!=2 || (off>=16&&off<68))return MEMTX_ERROR;
    if(off>=0x48 && (v&~7ULL))return MEMTX_ERROR;
    if(off==12){
        if(v&16){
            d->done=false;
            if(++d->acks<=3)fprintf(stderr,"R5CP9 ADC unit=%u ack=%u time=%"PRId64"\n",
                                     d->id,d->acks,now9());
        }
        v&=~17u;
    }
    if(off==4 && (v&1)){
        if(d->busy)return MEMTX_ERROR;
        d->mask=d->conf[0]&0xfff;
        d->busy=true;d->starts++;
        timer_mod(d->timer,now9()+1000);
        v&=~1u;
    }
    d->conf[off/4]=v;
    adc_line_b(d);
    return MEMTX_OK;
}
BUS9(reset_ops_b,reset_read_b,reset_write_b);
static const MemoryRegionOps adc_ops_b={
    .read_with_attrs=adc_read_b,.write_with_attrs=adc_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=2,.max_access_size=2},
    .impl={.min_access_size=2,.max_access_size=2}};
static void r5_adc_b(MachineState *m,DeviceState *dist,R5System9 *s)
{
    AnalogB *b=g_new0(AnalogB,1);
    b->scu=s;b->held=3u<<20;
    for(unsigned i=0;i<2;i++){
        AdcB *a=&b->adc[i];
        a->block=b;a->id=i;
        a->timer=timer_new_ns(QEMU_CLOCK_VIRTUAL,adc_complete_b,a);
        a->irq=qdev_get_gpio_in(dist,452+i-32);
    }
    memory_region_init_io(&b->reset,OBJECT(m),&reset_ops_b,b,"r5-reset360",12);
    memory_region_add_subregion_overlap(get_system_memory(),0xf1388360,&b->reset,1);
    memory_region_init_io(&b->ports,OBJECT(m),&adc_ops_b,b,"r5-analog-input",8192);
    memory_region_add_subregion(get_system_memory(),0xf1040000,&b->ports);
}
