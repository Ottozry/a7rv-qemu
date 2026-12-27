/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 CetusSlvsecMphy (381818, 381f1a..38234a, 382490..382712).
 * Two calibration domains and four physical lanes in each. Timing
 * estimates from driver delays, not measured on hardware. No video
 * packets, image DMA or image-complete interrupt are generated here.
 */
typedef struct {
    MemoryRegion phy,link;
    struct {
        uint32_t reg[64],started;
        int64_t calibration,settle;
        bool calibrated;
    } group[2];
    uint32_t receiver[0x700/4];
    uint32_t lane_strobes[2];
    int64_t change[2];
    unsigned commands;
} SlvsB;
static bool lane_port_b(unsigned k)
{
    if(k<0x40 || k>=0xc0)return false;
    switch(k&31){
    case 0:case 8:case 12:case 16:case 20:return true;
    default:return false;
    }
}
static bool phy_port_b(unsigned k)
{
    switch(k){
    case 0:case 8:case 12:case 0x2c:case 0xc0:case 0xc4:case 0xc8:
    case 0xd0:case 0xd8:case 0xdc:case 0xe0:case 0xe4:case 0xe8:case 0xfc:return true;
    default:return lane_port_b(k);
    }
}
static bool locked_b(SlvsB *s,unsigned b,unsigned lane)
{
    uint32_t *r=s->group[b].reg;
    uint32_t *l=r+0x10+8*lane;
    return s->group[b].calibrated && (r[0]&0x8000) && (r[0xfc/4]&1) &&
           !(l[3]&3) && (l[2]&0x50000200)==0x50000200 &&
           (s->group[b].started&(1u<<lane)) && now9()>=s->group[b].settle;
}
static MemTxResult phy_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    SlvsB *s=o;
    unsigned b=a>>8,k=a&255;
    if(a>=0x200 || n!=4 || a&3 || !phy_port_b(k))return MEMTX_ERROR;
    uint32_t *r=s->group[b].reg;
    *v=r[k/4];
    if(k==8 && (*v&0x800000) && now9()>=s->group[b].calibration){
        s->group[b].calibrated=true;*v|=0x2000000;
    }
    if(k==0xd0 && now9()>=s->group[b].settle)*v=0;
    if(lane_port_b(k) && (k&31)==8 && locked_b(s,b,(k-0x40)>>5))*v|=1;
    return MEMTX_OK;
}
static MemTxResult phy_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    SlvsB *s=o;
    unsigned b=a>>8,k=a&255;
    if(a>=0x200 || n!=4 || a&3 || !phy_port_b(k))return MEMTX_ERROR;
    uint32_t *r=s->group[b].reg;
    if(k==8){
        v&=~0x2000000;
        if((v&0x800000) && !(r[2]&0x800000)){
            s->group[b].calibrated=false;
            s->group[b].calibration=now9()+1000;
        }
    }
    if(k==0xd0){
        if(!v || v&~0xfffffull)return MEMTX_ERROR;
        if(now9()>=s->group[b].settle)r[k/4]=0;
        s->group[b].started|=v&15;
        s->group[b].started&=~((v>>16)&15);
        s->group[b].settle=now9()+1000;
        v|=r[k/4];
    }
    if(lane_port_b(k)){
        if((k&31)==8)v&=~1;
        if((k&31)==12)v&=~0x80000;
        if((k&31)==0)v&=~0x10000;
    }
    r[k/4]=v;
    return MEMTX_OK;
}
/* 95e09e, 95e0da, 3812a8 and 381634. A pair of link channels is
 * enabled or disabled together. Port 6d0 commits the selected setup.
 * Receiver start only acknowledges powered, locked physical lanes. */
static bool slvs_config_b(unsigned a)
{
    if(a<0x400){
        switch(a&255){
        case 0x3c:case 0x50:case 0x54:case 0x58:case 0x5c:case 0x60:
        case 0x64:case 0x84:case 0x88:return true;
        }
    }
    if((a>=0x690 && a<=0x6a0) || (a>=0x6b0 && a<=0x6c0))return true;
    switch(a){
    case 0x600:case 0x604:case 0x608:case 0x610:case 0x618:case 0x620:case 0x628:
    case 0x630:case 0x640:case 0x648:case 0x650:case 0x658:case 0x668:case 0x66c:
    case 0x674:case 0x67c:case 0x680:case 0x684:return true;
    default:return false;
    }
}
static MemTxResult slvs_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    SlvsB *s=o;
    if(n!=4 || (a&3) || a>=0x700)return MEMTX_ERROR;
    if(a==0x6e0){
        *v=(now9()<s->change[0]?0x100:0)|(now9()<s->change[1]?0x400:0);
        return MEMTX_OK;
    }
    bool status=false;
    if(a<0x200)switch(a&255){
    case 0x7c:case 0x80:case 0x98:case 0x9c:case 0xa0:case 0xb0:case 0xb4:
    case 0xb8:case 0xc0:case 0xf4:case 0xf8:status=true;break;
    }
    if(status || slvs_config_b(a) || (a>=0x6f0 && a<0x700) ||
       a==0x4a8 || a==0x4ac || a==0x5a8 || a==0x5ac){
        *v=s->receiver[a/4];return MEMTX_OK;
    }
    fprintf(stderr,"R5CP9 SLVS unknown R addr=%x\n",(unsigned)a);
    return MEMTX_ERROR;
}
static MemTxResult slvs_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    SlvsB *s=o;
    if(n!=4 || (a&3) || a>=0x700)return MEMTX_ERROR;
    uint32_t *r=s->receiver;
    /* Driver 3814ae..3814c0 emits a pair of one-hot strobes for
     * each enabled lane, stride two bits. Track both sets separately.
     * Neither an error indication nor a link-ready indication. */
    if(a==0x670 || a==0x678){
        if(!v || (v&(v-1)) || (v&~UINT64_C(0x55555555)))return MEMTX_ERROR;
        s->lane_strobes[(a-0x670)/8]|=v;
        return MEMTX_OK;
    }
    if(a==0x6d0 || a==0x6d4){
        unsigned b=(a-0x6d0)/4,active=0;
        if(v!=1)return MEMTX_ERROR;
        for(unsigned i=0;i<4;i++)if(locked_b(s,b,i))active|=1u<<i;
        s->change[b]=now9()+1000;
        for(unsigned i=0;i<2;i++)
            r[0x6f0/4+2*b+i]=active && (r[(0x50+b*0x100+i*0x200)/4]&1);
        if(++s->commands<=16 || !(s->commands&(s->commands-1))){
            fprintf(stderr,"R5CP9 SLVS setup link=%u lanes=%x/%x rate=%x time=%"PRId64"\n",
                    b,s->lane_strobes[0],s->lane_strobes[1],r[(0x54+0x100*b)/4],now9());
            fprintf(stderr,"R5CP9 SLVS link=%u locked=%x en=%x/%x n=%u time=%"PRId64"\n",
                    b,active,r[0x6f0/4+2*b],r[0x6f4/4+2*b],s->commands,now9());
        }
        return MEMTX_OK;
    }
    if(!slvs_config_b(a)){
        fprintf(stderr,"R5CP9 SLVS unknown W addr=%x data=%x\n",(unsigned)a,(unsigned)v);
        return MEMTX_ERROR;
    }
    r[a/4]=v;
    return MEMTX_OK;
}
#ifndef R5_SLVS_SELFTEST
static const MemoryRegionOps slvs_ops_b[]={
    {.read_with_attrs=phy_read_b,.write_with_attrs=phy_write_b,
     .endianness=DEVICE_LITTLE_ENDIAN,.valid={.min_access_size=4,.max_access_size=4},
     .impl={.min_access_size=4,.max_access_size=4}},
    {.read_with_attrs=slvs_read_b,.write_with_attrs=slvs_write_b,
     .endianness=DEVICE_LITTLE_ENDIAN,.valid={.min_access_size=4,.max_access_size=4},
     .impl={.min_access_size=4,.max_access_size=4}}
};
static SlvsB *r5_slvs_b(MachineState *m)
{
    SlvsB *s=g_new0(SlvsB,1);
    memory_region_init_io(&s->phy,OBJECT(m),slvs_ops_b,s,"r5-slvs-phy",0x200);
    memory_region_init_io(&s->link,OBJECT(m),slvs_ops_b+1,s,"r5-slvs-link",0x700);
    memory_region_add_subregion(get_system_memory(),0xf1248000,&s->phy);
    memory_region_add_subregion(get_system_memory(),0xf3490000,&s->link);
    return s;
}
#endif
