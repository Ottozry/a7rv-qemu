/* SPDX-License-Identifier: GPL-2.0-only
 * STP_BOOT at 51fe30 -> b6b8a4, register bases 115b7a4[7].
 * Config/reset only. No image job, output or end interrupt synthesized.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t r[0x1420/4];
    unsigned unit;
} StpB;
static uint32_t stp_mask_b(hwaddr a)
{
    if(a>=0x1400 && a<=0x141c)return UINT32_MAX;
    switch(a){
    case 0: case 4:return 0xb;
    case 8: case 12:return 0x3000b;
    case 0x10:return 0x101;
    case 0x14: case 0x18:return 1;
    case 0x20:return 0x10001;
    case 0x24: case 0x28: case 0x2c: case 0x1028: case 0x102c:return UINT32_MAX;
    case 0x40:return 0x301;
    default:return 0;
    }
}
static MemTxResult stp_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    StpB *s=o;
    if(n!=4 || (a&3) || !stp_mask_b(a))return MEMTX_ERROR;
    *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult stp_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    StpB *s=o;
    uint32_t mask=stp_mask_b(a);
    if(n!=4 || (a&3) || !mask || (v&~mask))return MEMTX_ERROR;
    if(a==0x40 && (v&1)){
        fprintf(stderr,"R5CP9 STP%u unsupported start=%x\n",s->unit,(unsigned)v);
        return MEMTX_ERROR;
    }
    if(a<0x10){
        if(a&4)s->r[(a-4)/4]&=~v;
        else s->r[a/4]|=v;
    }else if(a==0x102c)s->r[0x1028/4]&=~v;
    else s->r[a/4]=v;
    return MEMTX_OK;
}
BUS9(stp_ops_b,stp_read_b,stp_write_b);
static void r5_stp_b(MachineState *m)
{
    for(unsigned i=0;i<7;i++){
        StpB *s=g_new0(StpB,1);
        s->unit=i;
        memory_region_init_io(&s->bar,OBJECT(m),&stp_ops_b,s,"r5-stp",sizeof s->r);
        memory_region_add_subregion(get_system_memory(),0xf4030000+(i<<20),&s->bar);
    }
}
