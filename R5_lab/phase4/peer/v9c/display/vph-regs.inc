/* SPDX-License-Identifier: GPL-2.0-only
 * CP 4.00 VPH configuration above the original control page. This is
 * deliberately only a register file. No ready, completion, command effects,
 * pixel transfers, output masks, or changes to the existing IRQ wiring.
 * Use vph_table.py for the exact fixed-address leaf helper whitelist.
 * Include from vph.inc and call r5_vph_regs_c(m) inside r5_vph_b.
 */
#define VPH_RO_C (UINT64_C(1)<<32)
static const uint64_t vph_mask_c[0x10000/4]={
#include "vph-mask.inc"
#include "vph-indirect.inc"
};
typedef struct {
    MemoryRegion region;
    uint32_t reg[0x10000/4];
    unsigned faults;
} VphRegsC;
/* ba62a2..ba62ce updates 49 halfwords in each table. b7ef38/76/b4
 * pack two 11-bit values per word. No access to a 50th entry. */
static uint64_t vph_mask_at_c(hwaddr a)
{
    if((a>=0x7400 && a<=0x7460) || (a>=0x7480 && a<=0x74e0) ||
       (a>=0x7c00 && a<=0x7c60))
        return (a&0x7f)==0x60?0x7ffu:0x07ff07ffu;
    return vph_mask_c[a/4];
}

static MemTxResult vph_fault_c(VphRegsC *s,hwaddr a,uint64_t value,unsigned n,char op)
{
    if(++s->faults<=8)
        fprintf(stderr,"R5CP9 VPH unhandled %c offset=%"PRIx64" width=%u value=%"PRIx64"\n",
                op,(uint64_t)a,n,value);
    return MEMTX_ERROR;
}

static MemTxResult vph_reg_read_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    VphRegsC *s=o;
    (void)attrs;
    if(n!=4 || a>=0xff00 || (a&3) || !vph_mask_at_c(a+0x100))
        return vph_fault_c(s,a+0x100,0,n,'R');
    *v=s->reg[(a+0x100)/4];
    return MEMTX_OK;
}

static MemTxResult vph_reg_write_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    VphRegsC *s=o;
    (void)attrs;
    if(n!=4 || a>=0xff00 || (a&3))
        return vph_fault_c(s,a+0x100,v,n,'W');
    a+=0x100;
    uint32_t mask=(uint32_t)vph_mask_at_c(a);
    if(!mask || ((v^s->reg[a/4]) & ~(uint64_t)mask))
        return vph_fault_c(s,a,v,n,'W');
    s->reg[a/4]=(uint32_t)v;
    return MEMTX_OK;
}

#ifndef R5_VPH_REG_SELFTEST
BUS9(vph_reg_ops_c,vph_reg_read_c,vph_reg_write_c);
static VphRegsC *lcd_config_c;
static void r5_vph_regs_c(MachineState *m)
{
    VphRegsC *s=lcd_config_c=g_new0(VphRegsC,1);
    memory_region_init_io(&s->region,OBJECT(m),&vph_reg_ops_c,s,"r5-vph-config",0xff00);
    memory_region_add_subregion(get_system_memory(),0xf42a0100,&s->region);
}
#endif
#undef VPH_RO_C
