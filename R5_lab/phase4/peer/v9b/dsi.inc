/* SPDX-License-Identifier: GPL-2.0-only
 * CP DSI controller, 10aee44..10aef60, 704456, 7045xx..704e1e.
 * R5 driver checks PHY lock and clock stop separately at 7048a0 and
 * 7048e6. Cross-check: Linux dw-mipi-dsi.c. No panel or scanout yet.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t r[0x40c/4];
    int64_t ready;
    unsigned mask_writes;
} DsiB;
static bool dsi_slot_b(hwaddr a)
{
    switch(a){
    case 0x04:case 0x08:case 0x0c:case 0x10:case 0x14:case 0x18:
    case 0x2c:case 0x30:case 0x34:case 0x38:case 0x3c:case 0x40:
    case 0x44:case 0x48:case 0x4c:case 0x50:case 0x54:case 0x58:
    case 0x5c:case 0x60:case 0x68:case 0x6c:case 0x70:case 0x74:
    case 0x78:case 0x94:case 0x98:case 0x9c:case 0xa0:case 0xa4:
    case 0xb0:case 0xb4:case 0xb8:case 0xbc:case 0xc0:case 0xc4:
    case 0xc8:case 0x404:case 0x408:return true;
    default:return false;
    }
}
static MemTxResult dsi_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    DsiB *s=o;
    if(n!=4 || !dsi_slot_b(a))return MEMTX_ERROR;
    if(a==0xb0){
        *v=0;
        if((s->r[0xa0/4]&7)==7 && now9()>=s->ready){
            *v=1;
            if(!(s->r[0x94/4]&1))*v|=4;
        }
    }else if(a==0x74)*v=0x15; /* command and both data FIFOs empty */
    else *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult dsi_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    DsiB *s=o;
    if(n!=4 || !dsi_slot_b(a) || a==0x74 || a==0xb0 || a==0xbc || a==0xc0)
        return MEMTX_ERROR;
    if(a==0x6c || a==0x70){
        fprintf(stderr,"R5CP9 DSI pending TX off=%x\n",(unsigned)a);
        return MEMTX_ERROR;
    }
    if(a==0xa0 && (v&7)==7 && (s->r[0xa0/4]&7)!=7)
        s->ready=now9()+10000; /* provisional PLL startup */
    if(a==0xc8 && s->mask_writes++<4)
        fprintf(stderr,"R5CP9 DSI mask=%x time=%"PRId64"\n",(unsigned)v,now9());
    s->r[a/4]=v;
    return MEMTX_OK;
}
BUS9(dsi_ops_b,dsi_read_b,dsi_write_b);
static void r5_dsi_b(MachineState *m)
{
    DsiB *s=g_new0(DsiB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&dsi_ops_b,s,"r5-dsi",sizeof s->r);
    memory_region_add_subregion(get_system_memory(),0xf1250000,&s->bar);
}
