/* SPDX-License-Identifier: GPL-2.0-only
 * R5 CP HDMI TX, unplugged state only. Register array from 11810cc,
 * offset scaling from bcaa90. DW-HDMI block names cross-checked against
 * Linux drivers/gpu/drm/bridge/synopsys/dw-hdmi.h. No TV/EDID/HDCP peer.
 */
typedef struct { MemoryRegion bar, aux; uint8_t v[0x8000], control; unsigned seen; } HdmiB;
/* 0xbc7d54..72 maps one word at f12c0000. The two field descriptors
 * at 0x118395c share a byte (ff and 10). Isolated transmitter only. */
static MemTxResult hdmi_aux_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    HdmiB *s=o;
    if(n!=4 || a)return MEMTX_ERROR;
    *v=s->control;
    return MEMTX_OK;
}
static MemTxResult hdmi_aux_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    HdmiB *s=o;
    if(n!=4 || a || v>255)return MEMTX_ERROR;
    s->control=v;
    return MEMTX_OK;
}
BUS9(hdmi_aux_ops_b,hdmi_aux_read_b,hdmi_aux_write_b);
static MemTxResult hdmi_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    HdmiB *s=o;
    unsigned i=a/4;
    if(n!=4 || (a&3) || !hdmitx_mask_b[i])return MEMTX_ERROR;
    if(!s->seen++ || i==0x3004)
        if(s->seen<256)fprintf(stderr,"R5CP9 HDMITX disconnected reg=%x time=%"PRId64"\n",i,now9());
    *v=s->v[i];
    return MEMTX_OK;
}
static MemTxResult hdmi_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    HdmiB *s=o;
    unsigned i=a/4;
    if(n!=4 || (a&3) || !hdmitx_mask_b[i] || i==0x3004)return MEMTX_ERROR;
    if(i>=0x100 && i<=0x109)s->v[i]&=~v;
    else if(i==0x7e04 && v){
        s->v[0x105]|=1; /* A disconnected DDC transaction cannot see a sink. */
        fprintf(stderr,"R5CP9 HDMITX DDC no sink cmd=%x\n",(unsigned)v);
    }else if(i==0x3026 && v){
        fprintf(stderr,"R5CP9 HDMITX PHY operation unsupported\n");
        return MEMTX_ERROR;
    }else s->v[i]=v&hdmitx_mask_b[i];
    return MEMTX_OK;
}
BUS9(hdmi_ops_b,hdmi_read_b,hdmi_write_b);
static void r5_hdmi_b(MachineState *m)
{
    HdmiB *s=g_new0(HdmiB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&hdmi_ops_b,s,"r5-hdmi-unplugged",sizeof(s->v)*4);
    memory_region_add_subregion(get_system_memory(),0xf1280000,&s->bar);
    memory_region_init_io(&s->aux,OBJECT(m),&hdmi_aux_ops_b,s,"r5-hdmi-aux",4);
    memory_region_add_subregion(get_system_memory(),0xf12c0000,&s->aux);
}
