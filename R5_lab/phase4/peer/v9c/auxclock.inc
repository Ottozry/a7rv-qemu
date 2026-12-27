/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 bb9884..bb9b9e: timer channels 9..15, GIC 422..428.
 * Mode and divider follow the Sony timer in reference/qemu-sony-native.patch.
 * Keep the former CP clock model for the RTOS's separate 0..8 channels.
 */
typedef struct {
    MemoryRegion mmio;
    QEMUTimer *cmp;
    qemu_irq line;
    int64_t origin;
    uint32_t base,control,status,target;
    unsigned channel,hits;
} AuxClockB;
static int64_t aux_period_b(AuxClockB *s){return 250LL<<(s->control&7);}
static uint32_t aux_count_b(AuxClockB *s)
{
    return s->base+((s->control&0x1000)?(now9()-s->origin)/aux_period_b(s):0);
}
static void aux_line_b(AuxClockB *s)
{
    qemu_set_irq(s->line,(s->control&0x100) && (s->status&1));
}
static void aux_schedule_b(AuxClockB *s,bool fired)
{
    if(!(s->control&0x1000)){timer_del(s->cmp);return;}
    uint64_t rem=(uint32_t)(s->target-aux_count_b(s));
    if(!rem)rem=fired && (s->control&0x20)?1ULL<<32:1;
    timer_mod(s->cmp,now9()+(int64_t)rem*aux_period_b(s));
}
static void aux_fire_b(void *o)
{
    AuxClockB *s=o;
    if(!(s->control&0x1000))return;
    unsigned mode=s->control&0x30;
    s->base=mode?aux_count_b(s):0;
    s->origin=now9();
    if(mode==0x10)s->control&=~0x1000u;
    s->status|=1;
    if(++s->hits<=8 || !(s->hits&(s->hits-1)))
        fprintf(stderr,"R5CP9 aux timer=%u mode=%x target=%u n=%u time=%"PRId64"\n",
                s->channel,mode,s->target,s->hits,s->origin);
    aux_line_b(s);
    aux_schedule_b(s,true);
}
static MemTxResult aux_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    AuxClockB *s=o;
    if(n!=4)return MEMTX_ERROR;
    switch(a){
    case 0:*v=s->control;break;
    case 4:*v=s->status;break;
    case 8:*v=s->target;break;
    case 12:*v=aux_count_b(s);break;
    case 20:*v=s->base;break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult aux_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    AuxClockB *s=o;
    if(n!=4)return MEMTX_ERROR;
    switch(a){
    case 0:
        s->base=aux_count_b(s);
        s->origin=now9();
        if(v&0x80000000){s->base=0;s->target=UINT32_MAX;s->status=0;}
        if((v&0x1030)==0x1010 && !(s->control&0x1000))s->base=0;
        s->control=v&0x11137;
        break;
    case 4:s->status&=~v;aux_line_b(s);return MEMTX_OK;
    case 8:s->target=v;break;
    case 16:s->base=v;s->origin=now9();break;
    default:return MEMTX_ERROR;
    }
    aux_line_b(s);
    aux_schedule_b(s,false);
    return MEMTX_OK;
}
#ifndef R5_IMAGER_SELFTEST
static const MemoryRegionOps aux_ops_b={
    .read_with_attrs=aux_read_b,.write_with_attrs=aux_write_b,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
    .impl={.min_access_size=4,.max_access_size=4}
};
static void r5_auxclock_b(MachineState *m,DeviceState *dist,int ch)
{
    AuxClockB *s=g_new0(AuxClockB,1);
    s->line=qdev_get_gpio_in(dist,413+ch-32);
    s->channel=ch;
    s->cmp=timer_new_ns(QEMU_CLOCK_VIRTUAL,aux_fire_b,s);
    memory_region_init_io(&s->mmio,OBJECT(m),&aux_ops_b,s,"r5-auxclock",0x1000);
    memory_region_add_subregion(get_system_memory(),0xf1042000+ch*4096,&s->mmio);
}
#endif
