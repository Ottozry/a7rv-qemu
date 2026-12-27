/* SPDX-License-Identifier: GPL-2.0-only
 * CP 4.00 table 0x115ea78, three instances of six control words.
 * b6fd22..b6ff58 packs fields and reads each back before DSB.
 * No data, interrupt or transfer completion is inferred from this.
 */
typedef struct {
    MemoryRegion mr;
    uint32_t r[0x11c/4];
    unsigned unit;
} PanelCfgC;
static PanelCfgC *panel_cfg_c[3];
static uint32_t panel_cfg_mask_c(hwaddr a)
{
    switch(a){
    case 0x04:return 0x180;
    case 0x7c:return 0x1f000000;
    case 0x80:return 0x03130077;
    case 0xb8:return 0x711171ff;
    case 0x100:return 0x1020016b;
    case 0x118:return 1;
    default:return 0;
    }
}
static MemTxResult panel_cfg_rd_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    PanelCfgC *s=o;
    if(n!=4 || !panel_cfg_mask_c(a))return MEMTX_ERROR;
    *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult panel_cfg_wr_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    PanelCfgC *s=o;
    uint32_t mask=panel_cfg_mask_c(a);
    if(n!=4 || !mask || (v&~(uint64_t)mask)){
        fprintf(stderr,"R5CP9 panel cfg rejected unit=%u off=%x value=%x\n",
                s->unit,(unsigned)a,(unsigned)v);
        return MEMTX_ERROR;
    }
    s->r[a/4]=v;
    return MEMTX_OK;
}
BUS9(panel_cfg_ops_c,panel_cfg_rd_c,panel_cfg_wr_c);
static void r5_panel_cfg_c(MachineState *m)
{
    for(unsigned i=0;i<3;i++){
        PanelCfgC *s=panel_cfg_c[i]=g_new0(PanelCfgC,1);
        s->unit=i;
        memory_region_init_io(&s->mr,OBJECT(m),&panel_cfg_ops_c,s,
                              "r5-panel-cfg",sizeof(s->r));
        memory_region_add_subregion(get_system_memory(),0xf5541000+i*0x10000,&s->mr);
    }
}
