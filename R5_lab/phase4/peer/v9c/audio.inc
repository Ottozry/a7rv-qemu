/* SPDX-License-Identifier: GPL-2.0-only
 * AudioIP clocks and routing, b33f7a..b34542. Two 41-slot one-hot
 * selector arrays at +8800/+8900. No samples, streams, or status IRQs.
 */
typedef struct { MemoryRegion bar; uint32_t cfg[0xa90/4]; } AudioB;
static uint32_t audio_mask_b(hwaddr a)
{
    switch(a){
    case 0:return 0x1333;
    case 0x10:case 0x14:case 0x20:case 0x24:
    case 0x110:case 0x114:case 0x118:case 0x700:return 3;
    case 0x30:case 0x34:case 0x40:
    case 0x100:case 0x104:case 0x108:case 0x10c:case 0x11c:
    case 0x704:case 0x708:return 1;
    case 0x50:case 0x54:case 0x200:case 0x300:case 0x480:case 0x580:
    case 0xa80:case 0xa88:case 0xa8c:return UINT32_MAX;
    default:break;
    }
    if(a>=0x600 && a<=0x614)return UINT32_MAX;
    if((a>=0x800 && a<=0x8a0) || (a>=0x900 && a<=0x9a0))return UINT32_MAX;
    if(a>=0xa00 && a<=0xa60)return UINT32_MAX;
    return 0;
}
static MemTxResult aud_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    AudioB *s=o;
    if(n!=4 || (a&3) || !audio_mask_b(a))return MEMTX_ERROR;
    *v=s->cfg[a/4];
    return MEMTX_OK;
}
static MemTxResult aud_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    AudioB *s=o;
    uint32_t mask=audio_mask_b(a);
    if(n!=4 || (a&3) || !mask)return MEMTX_ERROR;
    if(a==0x50 || a==0x54)
        fprintf(stderr,"R5CP9 AudioIP route off=%x value=%x time=%"PRId64"\n",
                (unsigned)a,(unsigned)v,now9());
    s->cfg[a/4]=v&mask;
    return MEMTX_OK;
}
BUS9(audio_ops_b,aud_read_b,aud_write_b);
static void r5_audio_b(MachineState *m)
{
    AudioB *s=g_new0(AudioB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&audio_ops_b,s,"r5-audio-route",sizeof s->cfg);
    memory_region_add_subregion(get_system_memory(),0xf48a8000,&s->bar);
}
