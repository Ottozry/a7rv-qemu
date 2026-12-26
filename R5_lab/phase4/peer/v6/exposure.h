/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual 35 mm, f/4..16. The CP owns optical state; messages to the AP
 * are sent via the same bounded PCIe queue as the boot handshake.
 * Camera dial inputs below are from the AP's own assignment, not Qt keys. */
#include <math.h>
#define LC_WIDTH 640
#define LC_HEIGHT 480
#define LC_PIXELS (640u*480u)
#define LC_BYTES (LC_PIXELS*3u)
static const unsigned apertures[]={400,450,500,560,630,710,800,900,1000,1100,1300,1400,1600};
static const unsigned shutters[]={2,3,4,5,6,8,10,13,15,20,25,30,40,50,60,80,100,125,160,200,250,320,400,500,640,800,1000,1250,1600,2000,2500,3200,4000};
static const unsigned sensitivity[]={50,64,80,100,125,160,200,250,320,400,500,640,800,1000,1250,1600,2000,2500,3200,4000,5000,6400,8000,10000,12800,16000,20000,25600,32000,40000,51200,64000,80000,102400};
static struct {
    uint8_t *mem;
    unsigned medium,mode,source,epoch,crop,options,gate,rx,valid,dirty,iso_select;
    unsigned layout,serial,staged,visible,mp,seen,coordinate[3],presented;
    unsigned last_mask,turns,dropped,switched,params,control,initialized,cycles,missed;
    unsigned received,consumed,warnings;
    unsigned native_iso,native_crop,seeded,aspect,ae;
    unsigned packets,mp_changes,iso_flags,iso_label,iris_flags,shutter_flags;
    int iris,shutter,bias,shift;
    double ev,scene_ev,meter_iir,compensation;
    unsigned meter_stamp,meter_epoch,meter_cycle,meter_frame,meter_fov,meter_events;
    uint32_t hold[128];
    uint16_t plane[LC_PIXELS],stage_pixels[LC_PIXELS];
    uint8_t raw[LC_BYTES];
} lv;
static int limit_index(int index,int max)
{
    return index<0?0:index>max?max:index;
}
#ifdef R5_NATIVE_AE
#include "native_ae.h"
#else
static int nearby(const unsigned *set,unsigned end,double target)
{
    unsigned i=0;
    while(i+1<end && target*target>(double)set[i]*set[i+1])i++;
    return (int)i;
}
static void update_optics(void)
{
    unsigned old_av=cp.av,old_tv=cp.tv,old_iso=cp.iso;
    int s=lv.shutter,a=lv.iris,mode=lv.mode;
    unsigned requested=mode==1?0:lv.native_iso;
    int iso=lv.iso_select?(int)lv.iso_select+2:requested>=2?(int)requested-2:3;
    double change=exp2((mode==1?0.:lv.compensation)-lv.scene_ev);
    double factor=sensitivity[iso]/100.;
    if(mode==1 || mode==2){
        a=mode==1?3:limit_index(3+lv.shift,12);
        double f=400./apertures[a];
        s=nearby(shutters,33,125.*factor*f*f/change);
    }else if(mode==4){ /* A, the AP detent is 4 */
        double f=400./apertures[a];
        s=nearby(shutters,33,125.*factor*f*f/change);
    }else if(mode==3){
        a=nearby(apertures,13,400.*sqrt(125.*factor/shutters[s]/change));
    }
    /* With Auto ISO prefer a handheld speed over a long exposure, down
     * to the point where the virtual sensor reaches ISO 12800. */
    if(!lv.iso_select && requested<2 && (mode==1||mode==2||mode==4) && s<11){
        double f=400./apertures[a];
        s=nearby(shutters,12,125.*128.*f*f/change);
    }
    double base=125./shutters[s]*pow(400./apertures[a],2.);
    if(!lv.iso_select && requested<2)iso=3+nearby(sensitivity+3,22,100.*change/base);
    cp.av=apertures[a];cp.tv=shutters[s];cp.iso=8+iso;
    lv.ev=log2(base*sensitivity[iso]/100.);
    int delta=(int)lrint(3.*(lv.scene_ev+lv.ev-(mode==1?0.:lv.compensation)));
    int meter=limit_index(24+delta,48)-24;
    if(cp.meter!=meter){cp.pending|=32;cp.meter=meter;}
    if(cp.av!=old_av)cp.pending|=2;
    if(cp.tv!=old_tv)cp.pending|=4;
    if(cp.iso!=old_iso)cp.pending|=8;
    cp.revision++;
    lv.dirty=0;
}
#endif
void r5_imaging_attach(uint8_t *buf)
{
    lv.mem=buf;
    lv.mode=1;lv.medium=1;lv.shutter=17;lv.dirty=1;
}
void r5_imaging_mode(int key)
{
    if(key>='1' && key<='5'){lv.mode=(unsigned)key-'0';lv.shift=0;}
    else if(key=='i'||key=='v'||key=='q')lv.medium=key=='i'?1:key=='v'?2:3;
    else return;
    lv.dirty=1;lv.switched++;
}
static void latch_preference(unsigned key,unsigned value)
{
    if(key==0x2cf032d && value<=35)lv.native_iso=value;
    else if(key==0x2cf0339 && value<=40){
        /* AP's mixed sequence is 0, 1/3, 1/2, 2/3, 1 EV. */
        int e=(int)value-20;
        lv.bias=(int)round(e*.75);
        lv.compensation=e%4==2||e%4==-2?e*.25:lv.bias/3.;
    }
    else if(key==0x2cf027d && value<=2)lv.native_crop=value==0;
    else if(key==0x2cf01f5 && value<=3)lv.aspect=value;
    else if(key==0x2cf0349 && value<=4)lv.ae=value;
    else return;
    lv.dirty=1;
}
static void service_assignments(struct r5_peer *p)
{
    uint32_t *q=(uint32_t *)(lv.mem+0x300000);
    if(!lv.seeded && __atomic_load_n(q+2048,__ATOMIC_ACQUIRE)==0x36505246){
        latch_preference(0x2cf032d,q[2049]);
        latch_preference(0x2cf0339,q[2050]);
        latch_preference(0x2cf027d,q[2051]);
        latch_preference(0x2cf01f5,q[2053]);
        latch_preference(0x2cf0349,q[2054]);
        unsigned preset=q[2052];
        if((preset>>16)==1&&((preset>>8)&255)<=12&&(preset&255)<=32){
            lv.iris=(preset>>8)&255;
            lv.shutter=preset&255;
        }
        lv.seeded=1;
    }
    uint32_t w=__atomic_load_n(q,__ATOMIC_ACQUIRE);
    uint32_t r=__atomic_load_n(q+1,__ATOMIC_RELAXED);
    if(w-r>256){lv.warnings++;return;}
    while(r!=w){
        uint32_t *a=q+64+4*(r++%256);
        int step=(int32_t)a[2];
        if(a[0]==20){
            latch_preference(a[1],a[2]);
            if(lv.initialized)fprintf(p->log,"IM_PREF key=%x value=%u\n",a[1],a[2]);
            continue;
        }
        if(step<-12||step>12||!step||!lv.initialized)continue;
        unsigned k=a[0],item=a[1];
        if(k>=2&&k<=5&&lv.mode==2)lv.shift=limit_index(3+lv.shift+((k&1)?-step:step),12)-3;
        else if((k==2||k==4)&&(lv.mode==4||lv.mode==5))lv.iris=limit_index(lv.iris+step,12);
        else if((k==3||k==5)&&(lv.mode==3||lv.mode==5))lv.shutter=limit_index(lv.shutter+step,32);
        /* EV is applied from Backup_write, only if the AP accepted the turn. */
        else continue;
        lv.turns++;lv.dirty=1;
        if(lv.turns<201)fprintf(p->log,"IM_DIAL n=%u kind=%u item=%x step=%d at=%u\n",
                           lv.turns,k,item,step,p->presents);
    }
    __atomic_store_n(q+1,r,__ATOMIC_RELEASE);
    lv.received=__atomic_load_n(q+3,__ATOMIC_ACQUIRE);
    if(lv.initialized)__atomic_store_n(q+2052,0x10000u+(lv.iris<<8)+lv.shutter,__ATOMIC_RELEASE);
}
static void sensor_input(void)
{
    uint32_t *s=(uint32_t *)(lv.mem+128);
    uint32_t stamp=__atomic_load_n(s,__ATOMIC_ACQUIRE);
    if(!stamp || stamp&1 || stamp==lv.rx)return;
    uint32_t h[8];memcpy(h,s,sizeof(h));
#ifdef R5_CARD
    const unsigned last_gate=4; /* AP single-photo replay */
#else
    const unsigned last_gate=3;
#endif
    if(h[1]>4||h[3]>1||h[4]>25||h[6]>last_gate||(h[7]&&h[7]!=LC_BYTES))return;
    if(h[7])memcpy(lv.raw,lv.mem+0x100000,LC_BYTES);
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    if(__atomic_load_n(s,__ATOMIC_ACQUIRE)!=stamp){
        lv.valid=0;return;
    }
    if(lv.iso_select!=h[4])lv.dirty=1;
    lv.rx=stamp;lv.source=h[1];lv.epoch=h[2];lv.crop=h[3];lv.iso_select=h[4];
    lv.options=h[5];lv.gate=h[6];lv.valid=h[1]==0||h[7]==LC_BYTES;
}
/* Only called after the original LIRO transfer has passed the DMA checks.
 * A table record has a 16-bit type and index; 88 bytes per record. */
void r5_imaging_display(const uint8_t *data)
{
    if(!lv.mem)return;
    lv.staged=0;
    unsigned n=get32(data+20);
    if(n<3||n>64||get32(data+16)!=0x96100||get32(data+28)!=0x96100+n*88)return;
    const uint8_t *first=data+0x96100;
    uint32_t layout=0,mask=0;
    for(unsigned i=0;i<n;i++){
        const uint8_t *d=first+88*i;
        unsigned tag=get32(d),id=tag>>16,xy=get32(d+8),wh=get32(d+12);
        if((tag&65535)!=1 || get32(d+4)!=0x10001)continue;
        if(id==2&&wh==0x01e00280 && get32(d+16)==31)layout=1;
        if(id>=3 && id<=5 && wh==0x200012 && (xy&65535)<640 && (xy>>16)<480){
            mask|=1u<<(id-3);
            lv.hold[id]=xy;
#ifdef R5_NATIVE_AE
            memcpy(native_ae.stage[id-3],d,88);
#endif
        }
    }
    lv.hold[0]=layout;
    lv.hold[1]=get32(data+32);lv.hold[2]=mask;
    memcpy(lv.stage_pixels,data+256,sizeof(lv.stage_pixels));
    lv.staged=1;
}
static void commit_panel(struct r5_peer *p)
{
    if(!lv.mem||!lv.staged)return;
    lv.staged=0;
    lv.layout=lv.hold[0];lv.serial=lv.hold[1];lv.mp=lv.hold[2];lv.presented++;
#ifdef R5_NATIVE_AE
    for(unsigned i=0;i<3;i++){
        if((lv.mp&(1u<<i)) && memcmp(native_ae.layout[i],native_ae.stage[i],88)){
            memcpy(native_ae.layout[i],native_ae.stage[i],88);
            native_ae.seen|=1u<<i;
            lv.dirty=1;
        }
    }
#endif
    memcpy(lv.coordinate,lv.hold+3,sizeof(lv.coordinate));
    memcpy(lv.plane,lv.stage_pixels,sizeof(lv.plane));
    unsigned count=0,nonzero=0;
    for(unsigned i=0;i<LC_PIXELS;i+=16){
        if((lv.plane[i]&15)==0)count++;
        if(lv.plane[i])nonzero++;
    }
    lv.visible=lv.layout&&(nonzero>20||lv.initialized)&&count>LC_PIXELS/64;
    if(lv.mp!=lv.last_mask || lv.presented<4){
        fprintf(p->log,"IM_PANEL serial=%u number=%u layer=%u visible=%u mp=%x iso=%x av=%x tv=%x\n",
            lv.serial,lv.presented,lv.layout,lv.visible,lv.mp,
            lv.coordinate[0],lv.coordinate[1],lv.coordinate[2]);
        lv.last_mask=lv.mp;
    }
}
