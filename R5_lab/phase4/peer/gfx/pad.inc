/* SPDX-License-Identifier: GPL-2.0-or-later
 * Camera control pad. A voltage ladder is sampled by Sony's own ADC scan,
 * then by input.ko. Only one-character local key requests are accepted.
 * PBL registers +0/+4/+c/+10/+14 as in AlphaPrism research E9448.
 * Model-specific bands validated against the selected R5 default profile. */
#ifdef R5_DIAL
#include "../dial.h"
#ifdef R5_LIVE
#include "message-peer.h"
#endif
#endif
typedef struct R5Pad R5Pad;
typedef struct {
    R5Pad *pad;
    QEMUTimer *conversion;
    qemu_irq irq;
    unsigned id,busy,done,starts,reads,acks,pressed,last;
    uint16_t r[0x800];
} R5Adc;
struct R5Pad {
    R5Adc dev[2];
    MemoryRegion adc,sd,button;
    FILE *trace,*keys;
    QEMUTimer *tick;
    unsigned last,active,delay,sdreads,gpioreads;
    unsigned presses,fast;
#ifdef R5_STATION
    unsigned at_press;
    int64_t press_time;
#endif
    uint16_t drive;
#ifdef R5_DIAL
    uint32_t contacts;
#endif
};
static R5Pad *r5_pad;
static void r5_pad_stats(void){
    R5Pad *p=r5_pad;
    if(!p)return;
    for(unsigned i=0;i<2;i++){
        R5Adc *d=&p->dev[i];
        fprintf(p->trace,"ADC_SUM unit=%u starts=%u reads=%u acks=%u pressed=%u\n",
                         i,d->starts,d->reads,d->acks,d->pressed);
    }
    fprintf(p->trace,"PAD_SUM sd_reads=%u gpio_reads=%u events=%u\n",p->sdreads,p->gpioreads,p->presses);
    if(p->keys)fclose(p->keys);
}
static void r5_key_poll(void *opaque){
    R5Pad *p=opaque;
    int64_t now=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
    timer_mod(p->tick,now+20000000);
#ifdef R5_SCREEN
    if(r5_gfx->cm.retry){
        r5_gfx->cm.retry=0;
        if(r5_gfx->cm.dirty)r5_frame(r5_gfx);
    }
#endif
    if(!p->keys||r5_gfx->cm.draws<15)return;
    if(p->delay){p->delay--;return;}
    if(p->active){
#ifdef R5_STATION
        /* The camera reads the GPIO bank through its own ADC service and
         * GPIO scanner. Give the driver time to observe a physical hold
         * if Linux was delayed. This is a single edge, never a key retry. */
        unsigned polls=p->gpioreads-p->at_press;
#ifdef R5_LIRO_DISPLAY
        /* Only five GPIO input pins are now sampled per scan. A prolonged
         * hold generates repeated direction events in the stock menu. */
        unsigned samples=p->dev[0].starts-p->last;
        if((polls<35 || samples<7) && now-p->press_time<230000000)return;
#else
        if(polls<140 && now-p->press_time<300000000)return;
#endif
        fprintf(p->trace,"CONTACT n=%u gpio=%u elapsed=%"PRId64"\n",
                p->presses,polls,now-p->press_time);
#endif
        fprintf(p->trace,"KEY_UP n=%u key=%c draw=%u samples=%u reads=%u time=%"PRId64"\n",
           p->presses,p->active,r5_gfx->cm.draws,p->dev[0].starts-p->last,p->dev[0].pressed,now);
        p->active=0;p->drive=1023;p->delay=p->fast?11:34;
        return;
    }
    clearerr(p->keys);
    int c=fgetc(p->keys);
    if(c==EOF)return;
    switch(c){
    case 'e':p->drive=45;break;
    case 'u':p->drive=182;break;
    case 'l':p->drive=356;break;
    case 'd':p->drive=519;break;
    case 'r':p->drive=686;break;
    case 'm':case 'p':case 'c':case 'x':case 'f':break;
    default:
#ifdef R5_DIAL
        if(r5_set_dial(&p->contacts,c)){
#ifdef R5_LIVE
            r5_imaging_mode(c);
#endif
            fprintf(p->trace,"DIAL_SET key=%c level=%08x\n",c,p->contacts);
            break;
        }
#endif
        return;
    }
    p->active=c;p->delay=8;p->presses++;
#ifdef R5_STATION
    p->at_press=p->gpioreads;
    p->press_time=now;
#endif
    p->last=p->dev[0].starts;
    fprintf(p->trace,"KEY_DOWN n=%u key=%c adc=%u draw=%u time=%"PRId64"\n",
        p->presses,c,p->drive,r5_gfx->cm.draws,now);
}
static void r5_adc_complete(void *opaque){
    R5Adc *a=opaque;
    a->busy=0;a->done=1;
    qemu_irq_raise(a->irq);
}
#ifdef R5_LIVE
/* Conversion 1 is the driver's synchronous self-test. A busy host may
 * dispatch its timer after the polling loop has already timed out. Make
 * completion visible at the same virtual deadline on the MMIO path. */
static void r5_adc_sample_deadline(R5Adc *a){
    if(a->busy && a->starts==1 && timer_pending(a->conversion)&&
          timer_expire_time_ns(a->conversion)<=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)){
        timer_del(a->conversion);
        r5_adc_complete(a);
    }
}
#endif
#ifdef R5_PANEL_DMA
/* The original LIRO ADC interrupt handler reads these channels directly.
 * The lower selector is on channel 11 and the mode selector uses 16/17. */
static uint16_t r5_voltage(R5Pad *p,unsigned unit,unsigned port){
    unsigned c=unit*12+port;
    if(!c)return p->drive;
    static const uint16_t levels[]={128,512,896,45,182,356,519,519};
    for(unsigned i=0;i<G_N_ELEMENTS(levels);i++)
        if(c==(i<3?11:i<7?16:17) && (p->contacts&(1u<<(10+i))))return levels[i];
    return 1023;
}
#endif
static uint64_t r5_adc_load(void *opaque,hwaddr addr,unsigned size){
    R5Pad *p=opaque;
    R5Adc *a=&p->dev[(addr>>12)&1];
    unsigned off=addr&4095;
#ifdef R5_LIVE
    if(off==12||off==16)r5_adc_sample_deadline(a);
    if(a->starts==1&&a->last<80)fprintf(p->trace,"ADC_INIT R %04x busy=%u done=%u\n",(unsigned)addr,a->busy,a->done);
#endif
    uint16_t v=a->r[off>>1];
    if(off==12)v=(v&~1)|a->done;
    if(off==16)v=(v&~1)|a->busy;
    if(off>=20&&off<68){
        ++a->reads;
        if(!a->id&&off==20&&v!=1023)++a->pressed;
    }
    if(a->starts<=2&&++a->last<=25)
        fprintf(p->trace,"ADC R %04x %u %x\n",(unsigned)addr,size,v);
    return v;
}
static void r5_adc_store(void *opaque,hwaddr addr,uint64_t val,unsigned size){
    R5Pad *p=opaque;
    R5Adc *a=&p->dev[(addr>>12)&1];
    unsigned off=addr&4095;
#ifdef R5_LIVE
    if(a->starts==1 && a->last<80)fprintf(p->trace,"ADC_INIT W %04x val=%x busy=%u done=%u\n",
                      (unsigned)addr,(unsigned)val,a->busy,a->done);
#endif
    if(a->starts<2&&a->last++<25)
        fprintf(p->trace,"ADC W %04x %u %x\n",(unsigned)addr,size,(unsigned)val);
    if(off>=20&&off<68)return;
    a->r[off>>1]=val;
    if(off==12&&(val&16)){
        a->acks++;a->done=0;
        qemu_irq_lower(a->irq);
    }
    if(off==4&&(val&1)){
        for(unsigned port=0;port<12;port++)if(a->r[0]&(1u<<port)){
#ifdef R5_PANEL_DMA
            a->r[10+2*port]=r5_voltage(p,a->id,port);
#else
            a->r[10+2*port]=(port==0&&!a->id)?p->drive:1023;
#endif
        }
        if(!(a->starts&(a->starts+1)))
            fprintf(p->trace,"ADC_START unit=%u n=%u ports=%04x reads=%u acks=%u\n",
                     a->id,a->starts+1,a->r[0],a->reads,a->acks);
        a->busy=1;a->starts++;
        timer_mod(a->conversion,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
    }
}
static const MemoryRegionOps r5_adc_ops={
    .read=r5_adc_load,.write=r5_adc_store,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=2,.max_access_size=4},
    .impl={.min_access_size=2,.max_access_size=2},
};
static uint64_t r5_card_sense(void *opaque,hwaddr addr,unsigned size){
    R5Pad *p=opaque;
    if(++p->sdreads<=8)fprintf(p->trace,"SD_SENSE n=%u\n",p->sdreads);
    /* Active low SD detect, no card present. */
    return 1u<<24;
}
static uint64_t r5_gpio_sense(void *opaque,hwaddr addr,unsigned size){
    R5Pad *p=opaque;
    if(++p->gpioreads<=8)fprintf(p->trace,"PAD_GPIO n=%u\n",p->gpioreads);
    uint32_t level=p->active=='c'?0:1u<<18;
#ifdef R5_TRANSPORT
    /* Local peer ready on GPIO17.4. The direction keys use ADC0. */
    level|=1u<<4;
#endif
#ifdef R5_DIAL
    level|=p->contacts;
#endif
#ifdef R5_BOARD_BUTTONS
    const char codes[]="euldrmpxf";
    if(p->active){
        const char *hit=strchr(codes,p->active);
        if(hit)level|=1u<<(hit-codes+1);
    }
#endif
    return level;
}
static void r5_sense_ignore(void *opaque,hwaddr addr,uint64_t val,unsigned size){}
static const MemoryRegionOps r5_cd_ops={
    .read=r5_card_sense,.write=r5_sense_ignore,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
};
static const MemoryRegionOps r5_gpio_ops={
    .read=r5_gpio_sense,.write=r5_sense_ignore,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
};
static void r5_pad_install(MemoryRegion *sysmem,VirtMachineState *vms){
    if(!r5_gfx)return;
    R5Pad *p=r5_pad=g_new0(R5Pad,1);
    p->trace=r5_gfx->trace;
    p->fast=g_getenv("R5_PANEL_STREAM")!=NULL;
#ifdef R5_DIAL
    r5_set_dial(&p->contacts,'i');
    r5_set_dial(&p->contacts,'1');
    fprintf(p->trace,"DIAL_BOOT level=%08x\n",p->contacts);
#endif
    p->drive=1023;
    p->delay=p->fast?0:43;
    for(unsigned i=0;i<2;i++){
        R5Adc *d=&p->dev[i];
        d->pad=p;d->id=i;
        d->irq=qdev_get_gpio_in(vms->gic,264-32+i);
        d->conversion=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_adc_complete,d);
        for(unsigned j=0;j<12;j++)d->r[10+2*j]=1023;
    }
    memory_region_init_io(&p->adc,OBJECT(vms),&r5_adc_ops,p,"r5-pbl-adc",8192);
    memory_region_add_subregion_overlap(sysmem,0xf1040000,&p->adc,3);
    memory_region_init_io(&p->sd,OBJECT(vms),&r5_cd_ops,p,"r5-card-detect",4);
    memory_region_add_subregion_overlap(sysmem,0xf1388f44,&p->sd,3);
    memory_region_init_io(&p->button,OBJECT(vms),&r5_gpio_ops,p,"r5-gpio-key",4);
    memory_region_add_subregion_overlap(sysmem,0xf102e010,&p->button,3);
    const char *keys=g_getenv("R5_KEY_PATH");
    if(keys&&*keys){
        p->keys=fopen(keys,"rb");
        if(!p->keys){perror("pad");exit(1);}
        p->tick=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_key_poll,p);
        timer_mod(p->tick,10000000);
    }
    atexit(r5_pad_stats);
}
