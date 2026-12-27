/* SPDX-License-Identifier: GPL-2.0-only
 * RcHwAccess + RcHwAccessDst. Hardware list e61114..e6163f, constructors
 * b66728 and b67510. Both hold the control page at +0 and the channel
 * parameters at +2000. Never turn setup into a transfer or raise a fake IRQ.
 */
#include "aif.inc"
typedef struct {
    MemoryRegion bar;
    AifB aif;
    uint32_t base;
    bool dst;
    uint32_t gates[2], controls[0x68/4], params[0xb8/4];
    uint32_t coeff[2][0x210/4], table[2][0x1000/4], blend[12], select[9];
    uint32_t stream[4][0x114/4];
    unsigned logs, transfers;
    qemu_irq ends[2];
} RcBankB;
static RcBankB *dstlv_c[2];
/* Guest vector pairs e75334..a3, AIF nibbles consumed by b65b4a.
 * Keep the lines level sensitive until W1C, including masked delivery. */
static void rc_notify_c(RcBankB *s)
{
    const unsigned pending=s->aif.common[0]&s->aif.common[2];
    for(unsigned i=0;i<2;i++)
        if(s->ends[i])qemu_set_irq(s->ends[i],!!(pending&(0xffu<<(8*i))));
}
static MemTxResult rc_access_b(RcBankB *s,hwaddr a,uint64_t *v,unsigned n,bool wr)
{
    uint32_t *p=NULL;
    /* Stock RcHwAccessDst b67536..b6756a constructs the paired
     * coefficient banks and a source selector. b66baa/b66bca use
     * 484-byte copies starting at +10, b66b06 writes the tail.
     * No transfer event can be caused by the parameter RAM. */
    if(s->dst && (a>>12==4 || a>>12==7)){
        unsigned off=a&0xfff;
        if((n!=4 && n!=8) || (a&3) || off+n>0x210 ||
           (off<0x200 && off+n>0x1f4))goto bad;
        p=&s->coeff[a>>12==7][off/4];
        if(wr){p[0]=*v;if(n==8)p[1]=*v>>32;}
        else *v=p[0]|(n==8?(uint64_t)p[1]<<32:0);
        goto trace;
    }
    if(n!=4 || (a&3))goto bad;
    /* DSTLV rows e613ac/e613f0. b67554/5a, b672c0..b673e4,
     * b679ac..b67b4c: four separately selected transfer front ends.
     * Never generate data/interrupts from programming these fields. */
    if(s->dst && (s->base==0xf3c90000u || s->base==0xf3d90000u) &&
       a>=0xb000 && a<=0xe110){
        unsigned off=a&4095;
        switch(off){
        case 0x0c:case 0x110:if(wr)goto bad;break;
        case 0x10:case 0x1c:case 0x20:case 0x24:case 0x28:case 0x2c:
        case 0x30:case 0x34:case 0x54:case 0x58:case 0x5c:case 0x60:
        case 0x100:case 0x104:case 0x108:break;
        default:goto bad;
        }
        p=&s->stream[(a>>12)-11][off/4];
        if(wr)*p=*v;else *v=*p;
        goto trace;
    }
    if(s->dst && (a>>12==5 || a>>12==8) && (a&4095)!=4)
        p=&s->table[a>>12==8][(a&4095)/4]; /* b66bf8, b678f2 */
    /* b67834..5c writes two consecutive groups, skipping 0x0c. */
    if(s->dst && a>=0x9000 && a<=0x9020 && a!=0x900c)
        p=&s->select[(a-0x9000)/4];
    if(s->dst && (a==0x6004 || a==0x601c || a==0x6024 || a==0x602c))
        p=&s->blend[(a&4095)/4]; /* b677f4..b6782e */
    if(p){if(wr)*p=*v;else *v=*p;goto trace;}
    /* b66cd6 -> b2aec8; two channels on sources, four on destinations. */
    if(a>=0x1000 && a<0x2000){
        if(!aif_access_b(&s->aif,s->base+0x1000,s->dst?4:2,a-0x1000,v,wr))goto bad;
        if(wr && (a==0x1000 || a==0x1008))rc_notify_c(s);
        goto trace;
    }
    if(a<16){
        /* b667b2..b66808: two pairs of set/clear ports. */
        p=&s->gates[a>>3];
        if(wr){
            /* The second dst gate group is literal in b67592..9c,
             * additional to the masks loaded from the e613ac row. */
            uint32_t mask=(a&8)?(s->dst?0x67fbff:0x77fff):(s->dst?0x6707:0x303);
            if(*v&~mask)goto bad;
            if(a&4)*p&=~*v;
            else *p|=*v;
        }else *v=*p;
        goto trace;
    }
    switch(a){
    case 0x10: case 0x14: case 0x18: case 0x1c: case 0x28: case 0x2c:
    case 0x50: case 0x54: p=&s->controls[a/4];break;
    /* b69164 -> b668a0 and b693a4/aa/b2 -> b668f2/b6690c.
     * Source and destination share both parameter and start words. */
    case 0x24: case 0x34:p=&s->controls[a/4];break;
    case 0x3c: case 0x40: case 0x58: case 0x64:
        if(s->dst)p=&s->controls[a/4];
        break;
    /* b66926..b66aa0, b67740..b677e4 */
    case 0x2000: case 0x2004: case 0x2008: case 0x200c: case 0x2010:
    case 0x2018: case 0x201c: case 0x2020: case 0x2024: case 0x2028:
    case 0x202c: case 0x2030: case 0x2034: case 0x2038: case 0x203c:
    case 0x2040: case 0x2044: case 0x2048: case 0x2070: case 0x2074:
        p=&s->params[(a-0x2000)/4];break;
    case 0x2050:case 0x20b4: if(s->dst)p=&s->params[(a-0x2000)/4];break;
    }
    if(!p)goto bad;
    if(wr)*p=*v;
    else *v=*p;
trace:
    if(wr && (++s->logs<=32 || !(s->logs&(s->logs-1))))
        fprintf(stderr,"R5CP9 RC base=%x off=%x value=%x n=%u time=%"PRId64"\n",
                s->base,(unsigned)a,(unsigned)*v,s->logs,now9());
    return MEMTX_OK;
bad:
    fprintf(stderr,"R5CP9 RC unhandled %c addr=%x value=%x size=%u\n",
            wr?'W':'R',s->base+(unsigned)a,wr?(uint32_t)*v:0,n);
    return MEMTX_ERROR;
}
static MemTxResult rc_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{ return rc_access_b(o,a,v,n,false); }
static MemTxResult rc_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{ return rc_access_b(o,a,&v,n,true); }
static const MemoryRegionOps rc_ops_b={
    .read_with_attrs=rc_read_b,.write_with_attrs=rc_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=8},
    .impl={.min_access_size=4,.max_access_size=8}};
static void r5_rc_b(MachineState *m,DeviceState *dist)
{
    static const uint16_t src[]={0xf404,0xf414,0xf424,0xf434,0xf406,0xf416,0xf426,0xf436,
        0xf407,0xf417,0xf427,0xf437,0xf35b,0xf35e,0xf454,0xf464,0xf456,0xf466,
        0xf457,0xf467,0xf444,0xf446,0xf447};
    static const uint16_t dst[]={0xf40b,0xf41b,0xf40c,0xf41c,0xf3c9,0xf3d9,
        0xf45b,0xf45c,0xf3e9,0xf44b};
    for(unsigned i=0;i<G_N_ELEMENTS(src)+G_N_ELEMENTS(dst);i++){
        RcBankB *s=g_new0(RcBankB,1);
        s->dst=i>=G_N_ELEMENTS(src);
        s->base=(uint32_t)(s->dst?dst[i-G_N_ELEMENTS(src)]:src[i])<<16;
        bool lv=s->base==0xf3c90000u || s->base==0xf3d90000u;
        if(lv){
            unsigned index=s->base==0xf3d90000u;
            dstlv_c[index]=s;
            for(unsigned j=0;j<2;j++)
                s->ends[j]=qdev_get_gpio_in(dist,66+2*index+j-32);
        }
        memory_region_init_io(&s->bar,OBJECT(m),&rc_ops_b,s,"r5-rc",
                              lv?0xe114:(s->dst?0x9024:0x2078));
        memory_region_add_subregion(get_system_memory(),s->base,&s->bar);
    }
}
