/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual still decoder. The source is the verified PCI readback of the
 * bitstream sent by the guest, never a host filename or a display capture.
 * A foreground job and a prefetch may be active at the same time. */
#include "limits8.h"
#define SDF_QUEUE8 0x9056000fu
struct sdf8_job {
    unsigned transferred,seq,issued,output,cookie,lane,wh,xy;
    struct r5_msg origin;
};
static struct sdf8_job sdf8[2];
static struct sdf8_job transforms8[4];
/* ADF consumes a particular leased YC surface. A read-ahead request
 * must never replace the latched image while another lease is active. */
static struct plane8 {
    uint32_t handle,seq,crc;
    uint8_t rgb[LC_BYTES];
} planes8[6],scanout8;
static uint32_t sdf8_next;
static uint32_t *sdf_stat8(unsigned idx){
    return (uint32_t*)(card_port+1024+64*idx);
}
static uint8_t *sdf_mem8(unsigned idx){
    return card_port+0x800000+idx*SDF_STRIDE8;
}
void r5_sdf_input(uint64_t base,const uint8_t *data,size_t size);
void r5_sdf_input(uint64_t base,const uint8_t *data,size_t size){
    if(!card_port || !size || size>JPEG_CAP8 || base<JPEG_BUS8 || base>=JPEG_BUS8+2u*JPEG_BANK8)return;
    unsigned i=base<JPEG_BUS8+JPEG_BANK8?0:1;
    size_t off=base-(i?JPEG_BUS8+JPEG_BANK8:JPEG_BUS8);
    struct sdf8_job *j=&sdf8[i];
    if(j->issued || off+size>JPEG_CAP8 || (off && off!=j->transferred))return;
    memcpy(sdf_mem8(i)+off,data,size);
    j->transferred=off+size;
}
static int lease8(uint32_t h,uint32_t unit){
    unsigned i=h&1023u;
    if(i>=POOL_COUNT || !slots[i].live || slots[i].handle!=h || pool_layout[i].unit!=unit)
        return -1;
    return i;
}
static struct plane8 *plane8(uint32_t h){
    int index=lease8(h,0x50b3f);
    if(index<0)return NULL;
    unsigned k=(pool_layout[index].bus-(BUS_START+0x100000))/0x4fb000;
    return k<6?planes8+k:NULL;
}
/* The AP also requests a local 640x480 prefetch. Publish one 8-bit
 * 4:2:2 surface per SDF lease in the unused 4..8 MiB board aperture.
 * Include the handle generation. This is deliberately independent of
 * the current scanout, since prefetch usually belongs to another image. */
static void cache_plane8(const struct plane8 *a){
    unsigned k=a-planes8;
    uint32_t *ticket=(uint32_t*)(card_port+0x500)+k;
    uint8_t *dst=card_port+0x400000+k*0x96000;
    _Static_assert(0x400000+6*0x96000<=0x800000,"YC scratch area");
    __atomic_store_n(ticket,0,__ATOMIC_RELEASE);
    for(unsigned i=0;i<640*480;i+=2){
        const uint8_t *v=a->rgb+3*i,*u=v+3;
        int r=v[0]+u[0],g=v[1]+u[1],b=v[2]+u[2];
        *dst++=128+((-38*r-74*g+112*b+256)>>9);
        *dst++=16+((66*v[0]+129*v[1]+25*v[2]+128)>>8);
        *dst++=128+((112*r-94*g-18*b+256)>>9);
        *dst++=16+((66*u[0]+129*u[1]+25*u[2]+128)>>8);
    }
    __atomic_store_n(ticket,a->handle,__ATOMIC_RELEASE);
}
/* Functional remote 1920x1088 4:2:2 backing for ICDT reads. Each pixel
 * pair uses 40 bits. The panel has a separate RGB view of the same frame.
 * No claim about the physical ISP's proprietary packing or colorimetry. */
static void yc_store8(struct r5_peer *p,const struct plane8 *a,uint32_t wh,uint32_t xy){
    unsigned x0=xy&65535,y0=xy>>16,w=wh&65535,h=wh>>16;
    if(!p->yc||w<2||!h||x0+w>1920||y0+h>1088||(x0&1)||(w&1))return;
    cache_plane8(a);
    uint8_t *mem=p->yc+(a-planes8)*0x4fb000;
    memset(mem,0,0x4fb000);
    unsigned sx=640,sy=426;
    if(w*sy>sx*h)sy=sx*h/w;
    else sx=sy*w/h;
    if(!sx||!sy)return;
    unsigned cols[1920];
    for(unsigned i=0;i<w;i++)cols[i]=3*((640-sx)/2+sx*i/w);
    for(unsigned y=0;y<h;y++){
        uint8_t *dst=mem+((y0+y)*1920+x0)/2*5;
        const uint8_t *line=a->rgb+((480-sy)/2+y*sy/h)*640*3;
        for(unsigned x=0;x<w;x+=2){
            const uint8_t *v=line+cols[x],*u=line+cols[x+1];
            unsigned y1=64+((66*v[0]+129*v[1]+25*v[2]+32)>>6);
            unsigned y2=64+((66*u[0]+129*u[1]+25*u[2]+32)>>6);
            int r=v[0]+u[0],g=v[1]+u[1],b=v[2]+u[2];
            unsigned cb=512+((-38*r-74*g+112*b+64)>>7);
            unsigned cr=512+((112*r-94*g-18*b+64)>>7);
            uint64_t z=cb|(y1<<10)|(cr<<20)|((uint64_t)y2<<30);
            memcpy(dst,&z,5);
            dst+=5;
        }
    }
}
static struct r5_msg hist8[4];
static void histogram8(struct response *r){
    /* +3521a94 copies an entire 0x800 notification, checks 210c,
       and takes four 256-byte series starting at +10. */
    unsigned bins[4][256]={{0}},peak[4]={1,1,1,1};
    for(unsigned y=27;y<453;y++)for(unsigned x=0;x<640;x++){
        const uint8_t *v=scanout8.rgb+3*(y*640+x);
        unsigned l=(77*v[0]+150*v[1]+29*v[2]+128)>>8;
        bins[0][l]++;
        for(unsigned c=0;c<3;c++)bins[1+c][v[c]]++;
    }
    r->op=0x210c;r->w[0]=0x210c200d;r->w[1]=0x10800;r->n=2048;
    uint8_t *out=(uint8_t*)r->w+10;
    for(unsigned c=0;c<4;c++){
        for(unsigned i=0;i<256;i++)if(bins[c][i]>peak[c])peak[c]=bins[c][i];
        for(unsigned i=0;i<256;i++)out[c*256+i]=bins[c][i]*255/peak[c];
    }
}
static int vdf_request8(struct r5_peer *p,unsigned lane,const struct r5_msg *m,
                        const uint8_t *data,struct response *r){
    if(m->destination!=ADF_QUEUE || (m->source&0xfffff000u)!=0x81cf6000u)return 0;
    if(m->size==12 && get32(data)==0x0148200d && get32(data+4)==0x8001000c){
        if(data[8]!=1||data[9]>1||data[10]>1||data[11]||hist8[lane].source)return -109;
        if(!data[9])hist8[lane]=*m;
        r->op=0x148;r->w[0]=0x1148200d;r->w[1]=0x1000c;r->n=12;
        return 1;
    }
    if(m->size!=160 || get32(data)!=0x014f200d)return 0;
    uint32_t h=get32(data+12);
    struct plane8 *plane=plane8(h);
    if(get32(data+4)!=0x800100a0 || get32(data+8)!=0x50b3f)return -105;
    /* appFw+3521f00 vdf_update_yuv_for_auto_review latches this
       surface even when the AP retires the underlying handle later. */
    r->op=0x14f;r->w[0]=0x114f200d;r->w[1]=0x1000c;r->n=12;
    r->w[2]=!plane || !plane->seq || plane->handle!=h ||
        get32(data+16)!=pool_layout[h&1023].bus || get32(data+24)!=0x4fb000 ||
        slots[h&1023].opens!=1;
    if(!r->w[2]){
        /* On success the AP transfers ownership to VDF. It calls free
           itself only on error. Complete the scanout copy before giving
           this exact generation back to the six-slot DMM pool. */
        scanout8=*plane;
        __atomic_store_n((uint32_t*)(card_port+0x500)+(plane-planes8),0,__ATOMIC_RELEASE);
        slots[h&1023].opens=slots[h&1023].live=0;
    }
    fprintf(p->log,"SD8_VDF handle=%x seq=%u image=%08x status=%u\n",
            h,plane?plane->seq:0,plane?plane->crc:0,r->w[2]);
    return 1;
}
static void sdf_response8(struct response *r,unsigned op,int done,uint32_t err,uint32_t cookie){
    unsigned n=done?24:16;
    r->op=op;r->n=n+24;
    r->w[1]=0xa0a0a0a0;
    r->w[2]=r->n<<16|1;
    r->w[3]=24;r->w[4]=r->n;
    r->w[6]=(done?0x20002000u:0x10002000u)|(op<<16);
    r->w[7]=n;
    r->w[8]=err;r->w[9]=cookie;
}
static int sdf_request8(struct r5_peer *p,unsigned lane,const struct r5_msg *m,
                        const uint8_t *data,struct response *r){
    if(m->destination!=SDF_QUEUE8 || (m->source&0xfffff000u)!=0x80566000u ||
       !(m->source&0xfff) || m->size<36 || get32(data)!=m->source)return 0;
    if(m->size==288 && get32(data+24)==0x32000){
        /* ExecCmd_SDF_ResizeRotate. AP moves a YC image into the
           centered output rectangle, including the DISP transition. */
        if(get32(data+4)!=0xa0a0a0a0 || get32(data+8)!=0x1200001 ||
           get32(data+12)!=24 || get32(data+16)!=288 || get32(data+28)!=264 ||
           (get32(data+32)&65535)!=7 || get32(data+124)!=0x50b3f ||
           get32(data+208)!=0x50b3f)return -106;
        uint32_t from=get32(data+128),to=get32(data+212);
        struct plane8 *a=plane8(from),*b=plane8(to);
        if(!a||!b||!a->seq||a->handle!=from){
            sdf_response8(r,3,0,1,get32(data+32)>>16);return 1;
        }
        for(int k=0;k<4;k++){
            struct sdf8_job *t=transforms8+k;
            if(t->issued)continue;
            *b=*a;b->handle=to;b->seq=++sdf8_next;
            *t=(struct sdf8_job){.issued=1,.lane=lane,.origin=*m,.seq=b->seq,.output=to,
                .wh=get32(data+236),.xy=get32(data+232),.cookie=get32(data+32)>>16};
            fprintf(p->log,"SD8_YC input=%x output=%x seq=%u wh=%x xy=%x\n",
                    from,to,t->seq,t->wh,t->xy);
            sdf_response8(r,3,0,0,t->cookie);
            return 1;
        }
        sdf_response8(r,3,0,1,get32(data+32)>>16);return 1;
    }
    if(m->size!=196 || get32(data+24)!=0x52000)return 0;
    if(!card_port || get32(data+4)!=0xa0a0a0a0 || get32(data+8)!=0xc40001 ||
       get32(data+12)!=24 || get32(data+16)!=196 || get32(data+28)!=172 ||
       (get32(data+32)&65535)!=7 || !jpeg_unit8(get32(data+48)) ||
       get32(data+116)!=0x50b3f)return -101;
    uint32_t h=get32(data+52),out=get32(data+120),n=get32(data+64);
    int s=lease8(h,get32(data+48)),dest=lease8(out,0x50b3f);
    if(s<0 || dest<0 || n<8 || n>JPEG_CAP8 || n>pool_layout[s].bytes){
        sdf_response8(r,5,0,1,get32(data+32)>>16);return 1;
    }
    unsigned i=pool_layout[s].bus==JPEG_BUS8?0:1;
    struct sdf8_job *j=&sdf8[i];
    uint32_t *q=sdf_stat8(i);
    fprintf(p->log,"SD8_JPEG input=%x output=%x n=%u dma=%u wh=%x route=%x\n",
        h,out,n,j->transferred,get32(data+76),m->source);
    if(j->issued || j->transferred<n || get32(data+56) || get32(data+60)){
        sdf_response8(r,5,0,1,get32(data+32)>>16);return 1;
    }
    j->cookie=get32(data+32)>>16;
    j->wh=get32(data+144);j->xy=get32(data+140);
    j->seq=++sdf8_next;j->issued=1;j->output=out;
    j->origin=*m;j->lane=lane;j->transferred=0;
    q[2]=n;q[3]=out;
    __atomic_store_n(q,j->seq,__ATOMIC_RELEASE);
    sdf_response8(r,5,0,0,j->cookie);
    return 1;
}
