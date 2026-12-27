/* SPDX-License-Identifier: GPL-2.0-only
 * P2S control endpoint, local sensor serial output. CP +3829cc,
 * +95e890..+95e990 and IRQ 36 +382b60. Only a software strobe has
 * a source at present. Other routes remain armed without a trigger.
 * TX/receive and a volatile sensor register file. No factory serial
 * or calibration data. The reset value of unread locations is provisional.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t ports[0x8208/4];
    unsigned captures;
    int64_t latch_until;
    uint8_t tx[1024],wire[1024],valid[256];
    uint8_t sensor[65536],programmed[65536],rx[1024];
    unsigned rx_bytes,reads,writes;
    unsigned words,bytes,transfers;
    qemu_irq irq;
    QEMUTimer *shift;
    bool active;
} ImagerB;
#ifndef R5_IMAGER_SELFTEST
static ImagerB *camera_bus_c;
#endif
/* +a35a60..+a35de8 reads these monitor words via r8=0xf48080e4.
 * There is no external analogue source on this board. The monitor
 * inputs remain at their inactive electrical state. Unlisted holes
 * still fault, as do writes to read-only outputs. */
static bool img_monitor_b(hwaddr a)
{
    return (a>=0x8104 && a<=0x810c) || (a>=0x8114 && a<=0x8124) ||
           (a>=0x8130 && a<=0x8140) || (a>=0x8148 && a<=0x8158) ||
           (a>=0x8164 && a<=0x818c) || (a>=0x8198 && a<=0x81a4);
}
static bool img_config_b(hwaddr a)
{
    return a<=0x30 || a==0xa0 || (a>=0x300 && a<=0x30c) ||
            a==0x800 || a==0x808 || a==0x904 || a==0x908 ||
            (a>=0x4100 && a<=0x450c && (a&255)<=12 && (a>>8)!=0x42) ||
            (a>=0x4200 && a<=0x4230) ||
            /* a35974, a359a6, a34d94. Three sets of three channel
             * controls at +34h stride, a 16-bit mode, two split words. */
            (a>=0x8000 && a<=0x8094) || (a>=0x80e4 && a<=0x80ec) ||
            (a>=0x81cc && a<=0x81dc);
}
static void p2s_line_b(ImagerB *s)
{
    qemu_set_irq(s->irq,(s->ports[0x900/4]&s->ports[0x908/4]&1)!=0);
}
/* 95f768 writes byte runs, 95f824 sends four dummy bytes per read
 * address. 95e6b2 ends the run with a zero marker. Validate the
 * complete transfer before mutating the sensor. 95e7a6 strips the
 * three wire header bytes and reverses the RX register byte order. */
static bool p2s_shift_b(ImagerB *s,bool commit)
{
    unsigned n=s->bytes;
    uint8_t *p=s->wire;
    for(unsigned i=0;i<n;){
        if(!p[i])return i>0;
        if(i+5>n || p[i]!=0x81 || p[i+1]<4 || i+2+p[i+1]>n)return false;
        unsigned op=p[i+2],addr=(p[i+3]<<8)|p[i+4],len=p[i+1]-3;
        if(op==0x82){
            if((len&3) || addr+len/4>65536)return false;
            if(commit){
                unsigned unset=0;
                memset(s->rx,0,sizeof s->rx);
                s->rx_bytes=((len/4+3+3)/4+1)*4;
                for(unsigned j=0;j<len/4;j++){
                    s->rx[(3+j)^3]=s->sensor[addr+j];
                    if(!s->programmed[addr+j])++unset;
                }
                if(++s->reads<=32 || !(s->reads&(s->reads-1)))
                    fprintf(stderr,"R5CP9 P2S read addr=%04x bytes=%u unset=%u n=%u time=%"PRId64"\n",
                            addr,len/4,unset,s->reads,now9());
            }
        }else if(op==0x81){
            if(addr+len>65536)return false;
            if(commit){
                memcpy(s->sensor+addr,p+i+5,len);
                memset(s->programmed+addr,1,len);
                if(++s->writes<=64 || !(s->writes&(s->writes-1)))
                    fprintf(stderr,"R5CP9 P2S write addr=%04x bytes=%u first=%02x n=%u time=%"PRId64"\n",
                            addr,len,p[i+5],s->writes,now9());
            }
        }else return false;
        i+=2+p[i+1];
    }
    return false;
}
static void p2s_complete_b(void *opaque)
{
    ImagerB *s=opaque;
    if(!s->active)return;
    s->active=false;
    if(!p2s_shift_b(s,true))return;
#ifndef R5_IMAGER_SELFTEST
    /* Passive trace at the end of a successful transfer, prior to IRQ.
     * All times are device/host times, not firmware exposure decisions. */
    {
        static const char digit[]="0123456789abcdef";
        char packed[2*sizeof(s->wire)+1];
        for(unsigned j=0;j<s->bytes;j++){
            packed[2*j]=digit[s->wire[j]>>4];
            packed[2*j+1]=digit[s->wire[j]&15];
        }
        packed[2*s->bytes]=0;
        fprintf(stderr,"R5CP9 SENSOR tx=%u time=%"PRId64" host_us=%"PRId64" wire=%s\n",
                    s->transfers+1,now9(),g_get_monotonic_time(),packed);
    }
#endif
    s->ports[0x900/4]|=1;
    p2s_line_b(s);
    if(++s->transfers<=8)fprintf(stderr,"R5CP9 P2S shifted bytes=%u irqen=%u time=%"PRId64"\n",
                                 s->bytes,s->ports[0x908/4],now9());
}
static MemTxResult img_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    ImagerB *s=o;
    if(a>=0xa00 && a<0xe00 && !(a&3) && n==4){
        unsigned off=a-0xa00;
        if(off>=s->rx_bytes)return MEMTX_ERROR;
        uint8_t *p=s->rx+off;
        *v=(uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
        return MEMTX_OK;
    }
    if(n==2 && a==0x81cc){*v=s->ports[a/4]&0xffff;return MEMTX_OK;}
    if(n==4 && !(a&3) && (img_monitor_b(a) || (a>=0x81e0 && a<=0x8204))){
        *v=a==0x81e0 ? (now9()<s->latch_until) : s->ports[a/4];
        return MEMTX_OK;
    }
    if(n!=4 || (a&3) || (!img_config_b(a) && a!=0x900))return MEMTX_ERROR;
    *v=s->ports[a/4];return MEMTX_OK;
}
static MemTxResult img_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    ImagerB *s=o;
    if(n==2 && a==0x81cc){
        s->ports[a/4]=(s->ports[a/4]&0xffff0000)|(v&0xffff);
        return MEMTX_OK;
    }
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if(a==0x81e0){
        /* +a35dea strobes 1, polls busy, then consumes flags 10,14
         * and four low/high pairs. +a35a26 programs the two initial
         * split values at +81d0. Model one 24 MHz latch interval.
         * Only a connected FG encoder changes the split count. */
        int64_t now=now9();
        if(v!=1 || now<s->latch_until)return MEMTX_ERROR;
        s->latch_until=now+42;
        s->ports[0x81e4/4]=s->ports[0x80e4/4]&0x4400;
        for(unsigned i=0;i<4;i++){
            s->ports[0x81e8/4+i]=s->ports[0x81d0/4+i]&0xffff;
            s->ports[0x81f8/4+i]=0;
        }
#ifdef CP_CONTACTS9
        fg9_snapshot(s->ports,s->captures+1,now);
#endif
        if(++s->captures<=4 || !(s->captures&(s->captures-1)))
            fprintf(stderr,"R5CP9 latch n=%u mode=%x time=%"PRId64"\n",
                    s->captures,s->ports[0x81cc/4],now);
        return MEMTX_OK;
    }
    if(a>=0x81d0 && a<=0x81dc)v&=0xffff;
#ifdef CP_CONTACTS9
    if(a==0x81d0 || a==0x81d4)fg9_preload();
#endif
    if(a>=0x340 && a<0x740){
        unsigned word=(a-0x340)/4;
        stl_le_p(s->tx+word*4,v);
        if(!s->valid[word])s->words++;
        s->valid[word]=1;return MEMTX_OK;
    }
    if(!img_config_b(a))return MEMTX_ERROR;
    /* +773eb2..+774084 access a distinct central routing block,
     * with single-bit fields and full-word data at +8..1c and +24..2c. */
    switch(a){
    case 0x4200:v&=0x1171;break;
    case 0x4204:v&=0x7177;break;
    case 0x4220:v&=0x7001f;break;
    case 0x4230:v&=1;break;
    }
    if(a==0x904){
        s->ports[0x900/4]&=~v;
        p2s_line_b(s);return MEMTX_OK;
    }
    if(a==0x808 && v==1 && s->ports[0x800/4]==3 && !s->ports[0x808/4]){
        if(s->active || !s->words || !(s->ports[0x300/4]&1))return MEMTX_ERROR;
        for(unsigned i=0;i<s->words;i++)if(!s->valid[i])return MEMTX_ERROR;
        /* +95e8f8 moves the padded TX words; do not interpret payloads. */
        s->bytes=s->words*4;
        memcpy(s->wire,s->tx,s->bytes);
        if(!p2s_shift_b(s,false)){
            fprintf(stderr,"R5CP9 P2S unsupported bytes=%u",s->bytes);
            for(unsigned i=0;i<s->bytes && i<32;i++)fprintf(stderr," %02x",s->wire[i]);
            fprintf(stderr,"\n");return MEMTX_ERROR;
        }
        memset(s->valid,0,sizeof s->valid);
        s->words=0;s->active=true;
        unsigned div=1+(s->ports[0x308/4]&7);
        timer_mod(s->shift,now9()+((int64_t)s->bytes*8000*div+23)/24);
    }
    s->ports[a/4]=v;
    if(a==0x908)p2s_line_b(s);
    return MEMTX_OK;
}
#ifndef R5_IMAGER_SELFTEST
static const MemoryRegionOps img_ops_b={
    .read_with_attrs=img_read_b,.write_with_attrs=img_write_b,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=2,.max_access_size=4},
    .impl={.min_access_size=2,.max_access_size=4}
};
static void r5_imager_b(MachineState *m,DeviceState *dist)
{
    ImagerB *s=g_new0(ImagerB,1);
    camera_bus_c=s;
    s->irq=qdev_get_gpio_in(dist,36-32);
    s->shift=timer_new_ns(QEMU_CLOCK_VIRTUAL,p2s_complete_b,s);
    memory_region_init_io(&s->bar,OBJECT(m),&img_ops_b,s,"r5-imager-p2s",sizeof s->ports);
    memory_region_add_subregion(get_system_memory(),0xf4800000,&s->bar);
}
#endif
