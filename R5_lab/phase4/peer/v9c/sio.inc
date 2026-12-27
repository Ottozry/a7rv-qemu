/* SPDX-License-Identifier: GPL-2.0-only
 * Six CP synchronous serial ports. CP vector records e75c10..e75cb7,
 * lengths e67ff4, setup bb6d54..bb6f7e, ISR bb757e. FRONT is wired to
 * port 5. Unconnected lines idle high. External-clock mode stays armed.
 */
#include "front-panel.h"
typedef struct {
    MemoryRegion bar;
    QEMUTimer *timer;
    qemu_irq irq;
    uint32_t reg[20];
    uint8_t ram[256];
    unsigned port,shift_start,nbyte,shifts;
    FrontPanelC front;
    bool pending;
} SioB;
#define SIO_B_RUN (1u<<29)
#define SIO_B_EXT (1u<<24)
static void sio_line_b(SioB *s)
{
    qemu_set_irq(s->irq,s->pending && (s->reg[4]&(1u<<24)));
}
static void sio_idle_b(void *o)
{
    SioB *s=o;
    if(!(s->reg[0]&SIO_B_RUN))return;
    bool driven=false;
    if(s->port==5 && s->nbyte==128 && s->shift_start<=128){
        uint8_t *wire=&s->ram[s->shift_start];
        unsigned head=wire[0],echo=wire[0x65];
        s->front.key=plug9.key;
        driven=front_shift_c(&s->front,wire,s->nbyte);
        if(s->shifts<=16 || !(s->shifts&(s->shifts-1)) || (!driven&&s->front.invalid<8))
            fprintf(stderr,"R5CP9 FRONT shift=%u offset=%u tx=%02x echo=%02x rx=%02x rail=%02x pairs=%u invalid=%u time=%"PRId64"\n",
                    s->shifts,s->shift_start,head,echo,driven?wire[0]:255,driven?wire[0x7c]:255,
                    s->front.pairs,s->front.invalid,now9());
    }
    if(!driven)for(unsigned i=0;i<s->nbyte;i++)s->ram[(s->shift_start+i)&255]=0xff;
    s->reg[0]&=~SIO_B_RUN;
    s->pending=true;
    if(!driven && s->shifts<=4)
        fprintf(stderr,"R5CP9 SIO%u idle-high bytes=%u time=%"PRId64"\n",
                s->port,s->nbyte,now9());
    sio_line_b(s);
}
static void sio_begin_b(SioB *s)
{
    /* bb7276 and bb6e1e encode ceil(48MHz/(2*rate))-1. Bit 24
     * complementary to local clock bit 28 at bb72a4..bb72b2.
     * Byte window and role interpretation remain provisional. */
    unsigned div=(s->reg[5]>>24)|((s->reg[6]>>24)<<8);
    s->shift_start=s->reg[2]>>24;
    s->nbyte=(s->reg[3]>>24)+1;
    uint64_t ns=DIV_ROUND_UP(2ULL*(div+1)*8*s->nbyte*1000,48);
    if(++s->shifts<=4)
        fprintf(stderr,"R5CP9 SIO%u start control=%x mode=%x bytes=%u div=%u time=%"PRId64"\n",
                s->port,s->reg[0],s->reg[1],s->nbyte,div,now9());
    if(!(s->reg[0]&SIO_B_EXT))timer_mod(s->timer,now9()+ns);
}
static MemTxResult sio_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    SioB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if(a<sizeof(s->reg))*v=s->reg[a>>2];
    else if(a>=0x100 && a<0x200)*v=ldl_le_p(s->ram+(a-0x100));
    else return MEMTX_ERROR;
    return MEMTX_OK;
}
static MemTxResult sio_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    SioB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if(a>=0x100 && a<0x200){
        stl_le_p(s->ram+(a-0x100),v);
        return MEMTX_OK;
    }
    if(a>=sizeof(s->reg))return MEMTX_ERROR;
    if(!a){
        bool old=s->reg[0]&SIO_B_RUN;
        if(v&(1u<<31))s->pending=false;
        if(!(v&SIO_B_RUN))timer_del(s->timer);
        s->reg[0]=v&0x3d000000u; /* commands 31/30 are strobes; no overrun */
        if(!old && (v&SIO_B_RUN))sio_begin_b(s);
    }else{
        s->reg[a>>2]=v&0xff000000u;
        if(a==0x10)
            fprintf(stderr,"R5CP9 SIO%u mask=%x control=%x time=%"PRId64"\n",
                    s->port,(unsigned)v,s->reg[0],now9());
    }
    sio_line_b(s);
    return MEMTX_OK;
}
static const MemoryRegionOps sio_ops_b={
    .read_with_attrs=sio_read_b,.write_with_attrs=sio_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4}};
static void r5_sio_b(MachineState *m,DeviceState *dist)
{
    for(unsigned i=0;i<6;i++){
        SioB *s=g_new0(SioB,1);
        s->port=i;
        s->timer=timer_new_ns(QEMU_CLOCK_VIRTUAL,sio_idle_b,s);
        s->irq=qdev_get_gpio_in(dist,444+i-32);
        memory_region_init_io(&s->bar,OBJECT(m),&sio_ops_b,s,"r5-sio",0x200);
        memory_region_add_subregion(get_system_memory(),0xf1005000+i*0x1000,&s->bar);
    }
}
