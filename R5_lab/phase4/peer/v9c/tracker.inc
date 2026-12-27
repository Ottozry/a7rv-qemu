/* SPDX-License-Identifier: GPL-2.0-only
 * ILCE-7RM5 4.00 tracking TOP. Idle device with separate parameter RAM.
 * 26870c -> 776df8 samples MMU faults on the frame path, including
 * before a job. Nothing to fetch while idle. No matching/recognition,
 * result injection, guessed command completion or interrupt. */
typedef struct {
    MemoryRegion bar;
    uint32_t ram[512];
    struct { uint32_t pending,enable,control; } lane[7];
    uint32_t checks;
} TrackerB;

static int tracker_lane_b(hwaddr a)
{
    switch(a&~(hwaddr)0x3f){
    case 0x100:return 0;
    case 0x140:return 1;
    case 0x200:return 2;
    case 0x300:return 3;
    case 0x400:return 4;
    case 0x500:return 5;
    case 0x600:return 6;
    default:return -1;
    }
}
static MemTxResult tracker_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    TrackerB *s=o;
    if(n!=4 || (a&3) || a>=0x1800)return MEMTX_ERROR;
    if(a>=0x1000){*v=s->ram[(a-0x1000)/4];return MEMTX_OK;}
    switch(a){
    case 0x84:
        if(++s->checks<=4 || !(s->checks&(s->checks-1)))
            fprintf(stderr,"R5CP9 tracker idle MMU poll=%u time=%"PRId64"\n",s->checks,now9());
        *v=0;return MEMTX_OK;
    case 0x80:case 0x380:
    case 0x120:case 0x124:case 0x128:case 0x12c:
    case 0x160:case 0x164:case 0x168:case 0x16c:
    case 0x220:case 0x224:case 0x320:case 0x324:case 0x520:
        *v=0;return MEMTX_OK;
    }
    int i=tracker_lane_b(a);
    if(i<0)return MEMTX_ERROR;
    switch(a&0x3f){
    case 4:*v=s->lane[i].pending;return MEMTX_OK;
    case 8:*v=s->lane[i].enable;return MEMTX_OK;
    case 0x10:*v=s->lane[i].control;return MEMTX_OK;
    default:return MEMTX_ERROR;
    }
}
static MemTxResult tracker_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    TrackerB *s=o;
    if(n!=4 || (a&3) || a>=0x1800)return MEMTX_ERROR;
    /* 776d40..776d66, 512 parameter words. */
    if(a>=0x1000){s->ram[(a-0x1000)/4]=v;return MEMTX_OK;}
    if(a==0xc){
        fprintf(stderr,"R5CP9 tracker unsupported strobe=%"PRIx64"\n",v);
        return MEMTX_ERROR;
    }
    int i=tracker_lane_b(a);
    if(i<0)return MEMTX_ERROR;
    /* 776b58..776bfe reads then writes status. 776ca8 clears 7
     * independent status words with ff, then disables all masks. */
    switch(a&0x3f){
    case 4:s->lane[i].pending&=~v;return MEMTX_OK;
    case 8:s->lane[i].enable=v;return MEMTX_OK;
    case 0x10:s->lane[i].control=v;return MEMTX_OK;
    default:return MEMTX_ERROR;
    }
}
#ifndef R5_TRACKER_SELFTEST
static const MemoryRegionOps tracker_ops_b={
    .read_with_attrs=tracker_read_b,.write_with_attrs=tracker_write_b,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
    .impl={.min_access_size=4,.max_access_size=4}
};
static void r5_tracker_b(MachineState *m)
{
    TrackerB *s=g_new0(TrackerB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&tracker_ops_b,s,"r5-tracker-top",0x1800);
    memory_region_add_subregion(get_system_memory(),0xf3590000,&s->bar);
}
#endif
