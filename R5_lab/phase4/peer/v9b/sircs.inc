/* SPDX-License-Identifier: GPL-2.0-only
 * Idle GIR receiver, sircs_start 55d830 / stop 55d8c4.
 * No IR source attached. The ISR consumes FIFO data until status[4]
 * (55d716..55d71e). No receive / overrun interrupts in an empty unit.
 */
typedef struct { MemoryRegion bar; uint32_t reg[9]; unsigned changes; } GirB;
static MemTxResult gir_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    GirB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    switch(a){
    case 0: case 8: case 0x18: case 0x1c: case 0x20:*v=s->reg[a/4];break;
    case 0x10:*v=0x10;break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult gir_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    GirB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    switch(a){
    case 0:case 8:case 0x1c:case 0x20:s->reg[a/4]=v;break;
    case 0x18:s->reg[a/4]&=~v;break;
    default:return MEMTX_ERROR;
    }
    if(a==0x20 && s->changes++<4)
        fprintf(stderr,"R5CP9 GIR control=%x divider=%x mask=%x,%x FIFO empty\n",
                s->reg[0],s->reg[2],s->reg[7],s->reg[8]);
    return MEMTX_OK;
}
BUS9(gir_ops_b,gir_read_b,gir_write_b);
static void r5_gir_b(MachineState *m)
{
    GirB *s=g_new0(GirB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&gir_ops_b,s,"r5-gir",sizeof s->reg);
    memory_region_add_subregion(get_system_memory(),0xf1011000,&s->bar);
}
