/* SPDX-License-Identifier: GPL-2.0-only
 * Camera status notifications for the user-provided 7RM5 4.00 AP.
 * Names + lengths at appFw.so file offset 0x56df848, stride 24.
 * Field semantics compared to a7c2-qemu's virtual lens (see v0.6.md).
 * No guest pointers, no generic response to unknown operations. */
#ifndef R5_SENSOR_C
#define R5_SENSOR_C
_Static_assert(R5_LINK_PAYLOAD+R5_RING_SIZE*R5_LINK_SLOT<=R5_LANE_SIZE,"mailbox bounds");
static struct imager {
    unsigned transmitted,ack,fail,pending,armed,frames;
    unsigned av,tv,iso,revision;
    int meter;
    uint32_t settings[11],focus_y;
} cp;
#include "exposure.h"
#ifdef R5_CARD
static uint8_t *card_port;
void r5_card_attach(uint8_t *buf){card_port=buf;}
#endif
#include "sensor.h"
/* AP mp_distributor, message 0x9088076b. Consume a complete, bounded set
 * of the three exposure controls, not a copy of the entire display list.
 * Other TLVs can vary with camera state. They are skipped, never executed. */
static int mp_controls(struct r5_peer *p,const uint8_t *data,unsigned n)
{
    unsigned pos=8,seen=0,flags=0,requested=0,iris=0,shutter=0;
#ifdef R5_NATIVE_AE
    uint8_t mp_raw[52];
#endif
    if(n<8||get32(data)||get32(data+4)!=n-8)return 0;
    for(unsigned i=0;i<64&&n-pos>=8;i++){
        unsigned id=get32(data+pos),len=get32(data+pos+4);
        pos+=8;
        if(!len||len>n-pos)return 0;
        if(id>=0x15&&id<=0x17){
            unsigned bit=1u<<(id-0x15);
            if((seen&bit)||len!=(id==0x16?12u:20u))return 0;
            seen|=bit;
#ifdef R5_NATIVE_AE
            memcpy(mp_raw+(id==0x15?0:id==0x16?20:32),data+pos,len);
#endif
            if(id==0x15){
                flags=get32(data+pos);
                requested=get32(data+pos+12);
            }else if(id==0x16)iris=get32(data+pos+4);
            else shutter=get32(data+pos);
        }
        pos+=len;
    }
    if(pos!=n||seen!=7)return 0;
#ifdef R5_NATIVE_AE
    if(!lv.packets||memcmp(native_ae.mp,mp_raw,52)){
        memcpy(native_ae.mp,mp_raw,52);
        lv.dirty=1;
    }
#endif
    lv.packets++;
    if(lv.packets==1||lv.iso_flags!=flags||lv.iso_label!=requested||
        lv.iris_flags!=iris||lv.shutter_flags!=shutter){
        if(++lv.mp_changes<=100)
            fprintf(p->log,"IM_MP n=%u osd=%u iso=%u flags=%x iris=%x shutter=%x\n",
                lv.packets,lv.serial,requested,flags,iris,shutter);
        lv.iso_flags=flags;
        lv.iso_label=requested;
        lv.iris_flags=iris;
        lv.shutter_flags=shutter;
    }
    return 1;
}
static int cp_accept(struct r5_peer *p,const struct r5_msg *m,const uint8_t *data,uint32_t op,int rc,struct response *reply)
{
    uint32_t dest=m->destination;
    if(dest==0x9088076b&&!rc&&mp_controls(p,data,m->size)){
        reply->n=0;reply->op=0x76b;
        return 1;
    }
    if(rc>0 && dest==PANEL_REMOTE && op==0x2002)commit_panel(p);
    if(rc||m->source!=IMAGE_CLIENT||dest!=CAM_BACKGROUND||(op&0xffff)!=5)return rc;
    /* One-way CamUserIf registers. Latch only the known fixed fields. */
    static const struct {unsigned id,n;} registers[]={
        {0x402a,12},{0x40af,12},{0x4022,32},{0x4023,12},{0x4084,12},
        {0x4078,12},{0x40a2,12},{0x4048,12},{0x4029,16},{0x402d,24},{0x402e,12}
    };
    for(unsigned i=0;i<sizeof(registers)/sizeof(*registers);i++){
        if(op>>16!=registers[i].id || m->size!=registers[i].n)continue;
        cp.settings[i]=get32(data+8);
        if(registers[i].id==0x402d){
            static const unsigned native[]={2,1,0,3};
            unsigned b=data[8];
            if(b>3 && (b<5||b>8))return rc;
            lv.aspect=b<=3?native[b]:b-1;
            lv.dirty=1;
        }
        if(i==2){
            cp.settings[2]>>=16;
            cp.focus_y=get32(data+12)&65535;
        }
        if(++lv.params<201)fprintf(p->log,"IM_SETTING n=%u op=%x value=%x y=%u\n",
                   lv.params,op>>16,cp.settings[i],i==2?cp.focus_y:0);
        cp.armed=1;
#ifdef R5_CARD
        if(registers[i].id==0x402d){
            /* +3566a38..+3566a54 waits for a 12-byte reply. */
            memcpy(pipeline8.area,data+8,16);
            return mode_completed8(reply,data,op);
        }
#endif
        reply->n=0;reply->op=op>>16;
        return 1;
    }
    return rc;
}
static void cp_retired(struct r5_peer *p,struct r5_tx *sent,int status)
{
    if(sent->msg.source!=CAM_BACKGROUND||sent->msg.destination!=IMAGE_CLIENT||
           sent->msg.size<8||sent->payload[0]!=6)return;
    if(status)cp.fail++;else cp.ack++;
    if(cp.ack<60||status)fprintf(p->log,"IM_RETURN op=%x n=%u status=%d ok=%u bad=%u\n",
                get32(sent->payload)>>16,sent->msg.size,status,cp.ack,cp.fail);
}
#endif
