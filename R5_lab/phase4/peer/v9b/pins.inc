/* SPDX-License-Identifier: GPL-2.0-only
 * CP +badeec, +e66164, +bb6126, +bb6184, +e67e90.
 * One 2+2-bit selector and six groups of pad control latches.
 * Board-specific defaults from the local BK4 boot operation list.
 * Only explicit pad bits are known. Unspecified reset state is zero.
 */
typedef struct {
    MemoryRegion mux,pads,d3,d9;
    uint32_t data[256];
} PadsB;
static MemTxResult pad_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    if(n!=4 || (a&3) || (a&15)>8)return MEMTX_ERROR;
    *v=((uint32_t *)o)[a>>4];
    return MEMTX_OK;
}
static MemTxResult pad_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    uint32_t *reg=(uint32_t *)o+(a>>4);
    if(n!=4 || (a&3))return MEMTX_ERROR;
    switch(a&15){
    case 0:*reg=v;break;
    case 4:*reg|=v;break;
    case 8:*reg&=~v;break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult mux_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    if(v&~15ULL)return MEMTX_ERROR;
    MemTxResult status=pad_write_b(o,a,v,n,attrs);
    if(status==MEMTX_OK)fprintf(stderr,"R5CP9 SCU mux +%x write=%x state=%x\n",
                    0x250+(unsigned)a,(unsigned)v,*(uint32_t *)o);
    return status;
}
BUS9(pad_ops_b,pad_read_b,pad_write_b);
BUS9(mux_ops_b,pad_read_b,mux_write_b);
static void r5_pins_b(MachineState *m)
{
    PadsB *p=g_new0(PadsB,1);
    memcpy(p->data,cp_pad_reset,sizeof p->data);
    const struct {MemoryRegion *mem;unsigned base,len;const char *name;} regions[]={
        {&p->mux,0x250,12,"r5-pin-select"},{&p->pads,0x400,0x7e0,"r5-pad-config"},
        {&p->d3,0xd30,12,"r5-pad-d3"},{&p->d9,0xd90,12,"r5-pad-d9"}
    };
    for(unsigned i=0;i<G_N_ELEMENTS(regions);i++){
        unsigned base=regions[i].base;
        memory_region_init_io(regions[i].mem,OBJECT(m),i?&pad_ops_b:&mux_ops_b,
            p->data+(base>>4),regions[i].name,regions[i].len);
        memory_region_add_subregion_overlap(get_system_memory(),0xf1388000u+base,regions[i].mem,1);
    }
}
