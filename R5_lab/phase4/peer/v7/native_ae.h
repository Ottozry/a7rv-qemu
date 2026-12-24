/* SPDX-License-Identifier: GPL-2.0-only
 * Single-flight mailbox shared by the AP board and private ARM CP worker.
 * x86_64 WSL uses aligned 32-bit publication words. One writer per side.
 * No exposure replies until all four real CP function results are present. */
#include <zlib.h>
static struct {
    unsigned request, applied, fault;
    uint8_t image[88];
    uint8_t mp[52],stage[3][88],layout[3][88];
    unsigned seen,iso_auto,commands;
    uint8_t bitmaps[0x20000];
} native_ae;
static const struct {
    unsigned op,offset,size,mask;
} ae_slot[]={{0x201b,0,20,2},{0x200e,20,40,4},{0x2036,60,12,8},{0x201d,72,16,32}};
/* Stock CP bitmap blits. Validate dimensions once on DMA completion. */
struct r5_blit7 {
    uint16_t group,id;
    int16_t x,y;
    uint16_t width,height,pitch,bytes;
};
_Static_assert(sizeof(struct r5_blit7)==16,"CP bitmap command");
static int r5_native_widgets(struct r5_peer *p,const uint32_t *q)
{
    unsigned size=q[9],pos=4;
    if(size<4||size>sizeof(native_ae.bitmaps)||q[10]>1)return 0;
    memcpy(native_ae.bitmaps,lv.mem+0x200000,size);
    unsigned count=get32(native_ae.bitmaps);
    if(count>24||crc32(0,native_ae.bitmaps,size)!=q[11])return 0;
    for(unsigned i=0;i<count;i++){
        struct r5_blit7 b;
        if(sizeof(b)>size-pos)return 0;
        memcpy(&b,native_ae.bitmaps+pos,sizeof(b));
        pos+=sizeof(b);
        if(b.group>2||b.id>=668||!b.width||!b.height||b.width>b.pitch||b.pitch>160||
           b.height>64||b.bytes!=b.pitch*b.height*2u||b.bytes>size-pos||
           b.x>=640||b.x<=-(int)b.width||b.y>=480||b.y<=-(int)b.height)return 0;
        pos+=b.bytes;
    }
    if(pos!=size)return 0;
    native_ae.commands=count;
    native_ae.iso_auto=q[10];
    fprintf(p->log,"CP7_OSD seq=%u commands=%u bytes=%u crc=%08x auto=%u\n",
            native_ae.request,count,size,q[11],q[10]);
    return 1;
}
static unsigned r5_native_payload(unsigned code,uint8_t *buf)
{
    if(!native_ae.applied || native_ae.fault)return 0;
    for(unsigned i=0;i<4;i++)if(code==ae_slot[i].op){
        memcpy(buf,native_ae.image+ae_slot[i].offset,ae_slot[i].size);
        return ae_slot[i].size;
    }
    return 0;
}
static int r5_native_service(struct r5_peer *p)
{
    uint32_t *q=(uint32_t*)(lv.mem+0x304000);
    unsigned seq=native_ae.request;
    if(native_ae.fault)return 0;
    if(seq!=native_ae.applied && __atomic_load_n(q+1,__ATOMIC_ACQUIRE)==seq){
        const uint8_t *pkt=(const uint8_t*)(q+16);
        unsigned av=get32(pkt+8)&65535,tv=get32(pkt+32),iso=pkt[68];
        int meter=(int8_t)pkt[82];
        if(av<400||av>1600||get32(pkt+28)!=1||tv<2||tv>4000||iso<8||iso>41||pkt[83]!=1)
            goto bad;
        for(unsigned i=0;i<4;i++){
            unsigned off=ae_slot[i].offset;
            if(get32(pkt+off)!=((ae_slot[i].op<<16)|6))goto bad;
            if(!native_ae.applied || memcmp(pkt+off,native_ae.image+off,ae_slot[i].size))
                cp.pending|=ae_slot[i].mask;
        }
        if(!r5_native_widgets(p,q))goto bad;
        memcpy(native_ae.image,pkt,88);
        native_ae.applied=seq;
        cp.av=av;cp.tv=tv;cp.iso=iso;cp.meter=meter;
        /* Only the virtual sensor's physical response to actual lens,
         * integration time and gain. This value cannot feed the CP mailbox. */
        lv.ev=log2(125./tv*pow(400./av,2.)*sensitivity[iso-8]/100.);
        cp.revision++;
        fprintf(p->log,"CP7_APPLY seq=%u av=%u tv=%u iso=%u mm=%d crc=%08x pending=%x\n",
                seq,av,tv,iso,meter,(unsigned)crc32(0,pkt,88),cp.pending);
    }
    if(lv.dirty && lv.packets && native_ae.seen==7 && seq==native_ae.applied && !(cp.pending&46)){
        /* Only a detent, locks, ISO request, bias and calibrated light.
         * There is intentionally no host-selected time, f-number or meter. */
        unsigned iso=lv.iso_select?lv.iso_select+10:
                   (lv.mode==1||lv.native_iso<2?0:lv.native_iso+6);
        q[2]=lv.mode;q[3]=lv.iris;q[4]=lv.shutter;q[5]=lv.shift;
        q[6]=iso;q[7]=(int)lrint(6.*lv.compensation);
        q[8]=(uint32_t)lrint(65536.*exp2(lv.scene_ev));
        memcpy(q+64,native_ae.mp,52);
        memcpy(q+80,native_ae.layout,264);
        lv.dirty=0;
        native_ae.request=seq+1;
        __atomic_store_n(q,seq+1,__ATOMIC_RELEASE);
    }
    return native_ae.applied!=0;
bad:
    native_ae.fault=1;
    fprintf(p->log,"CP7_FAULT seq=%u invalid ARM response\n",seq);
    return 0;
}
