/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 ddl_jpeg_init (+506654, +5066a6) releases five instances.
 * The config at +1214 is read bytewise and written as a single word.
 * Sync selectors are shared by the imaging blocks (jump table +50f55c).
 * No JPEG job doorbell, stream, result or completion interrupt is emulated.
 */
static bool sync_slot_b(hwaddr a)
{
    return !(a&3)&&(a<=0x44 || (a>=0x58&&a<=0xe8) ||
                     (a>=0xf0&&a<=0x128) || a==0x130 || a==0x134);
}
static MemTxResult sync_sel_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    if(n!=4 || !sync_slot_b(a))return MEMTX_ERROR;
    *v=((uint32_t *)o)[a/4];
    return MEMTX_OK;
}
static MemTxResult sync_sel_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    if(n!=4 || !sync_slot_b(a))return MEMTX_ERROR;
    if(a>=0x118 && a<=0x128 && (v&~0x3003fULL))return MEMTX_ERROR;
    ((uint32_t *)o)[a/4]=v;
    return MEMTX_OK;
}
BUS9(sync_sel_ops_b,sync_sel_read_b,sync_sel_write_b);
static void r5_jpeg_b(MachineState *m)
{
    /* Instance +1214 is channel zero, offset 0x14, of the common port. */
    MemoryRegion *sel=g_new0(MemoryRegion,1);
    uint32_t *cfg=g_new0(uint32_t,0x138/4);
    memory_region_init_io(sel,OBJECT(m),&sync_sel_ops_b,cfg,"r5-sync-select",0x138);
    memory_region_add_subregion_overlap(get_system_memory(),0xf5410aa8,sel,1);
}
