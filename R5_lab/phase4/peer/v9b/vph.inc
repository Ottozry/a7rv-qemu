/* SPDX-License-Identifier: GPL-2.0-only
 * Video path config. b895c8 calls ba43c4. IRQ 160 at e756b4 -> ba2400.
 * Boot flags, field latches and W1C only. No ready or frame IRQ injection.
 */
typedef struct { MemoryRegion bar; uint32_t r[0xac/4]; qemu_irq irq; } VphB;
static bool vph_slot_b(hwaddr a)
{
    switch(a){
    case 0x28: case 0x2c: case 0x30: case 0x38: case 0x70: case 0x88:
    case 0xa0: case 0xa4: case 0xa8: return true;
    default:return a>=0x40 && a<=0x54;
    }
}
static MemTxResult vph_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    VphB *s=o;
    if(n!=4 || (a&3) || !vph_slot_b(a))return MEMTX_ERROR;
    *v=s->r[a/4];
    return MEMTX_OK;
}
static MemTxResult vph_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    VphB *s=o;
    if(n!=4 || (a&3) || !vph_slot_b(a) || a==0x88 || a==0xa0)return MEMTX_ERROR;
    if(a==0xa4)s->r[0xa0/4]&=~v;
    else if(a==0x2c)s->r[0x28/4]&=~v;
    else s->r[a/4]=v;
    qemu_set_irq(s->irq,(s->r[0xa0/4]&s->r[0xa8/4]&0xf0)!=0);
    return MEMTX_OK;
}
BUS9(vph_ops_b,vph_read_b,vph_write_b);
static void r5_vph_b(MachineState *m,DeviceState *dist)
{
    VphB *s=g_new0(VphB,1);
    s->irq=qdev_get_gpio_in(dist,160-32);
    memory_region_init_io(&s->bar,OBJECT(m),&vph_ops_b,s,"r5-video-ctrl",sizeof s->r);
    memory_region_add_subregion(get_system_memory(),0xf42a0000,&s->bar);
}
