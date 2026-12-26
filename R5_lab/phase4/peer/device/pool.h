/* SPDX-License-Identifier: GPL-2.0-only
 * Ephemeral DMM unit 0x63a. Two distinct 0x700 extents in reserved virtual DDR.
 * CPU 0x41e000000 -> bus 0x1e000000. No raw access or external DMA.
 */
#ifdef R5_CARD
#include "limits8.h"
#endif
#define POOL_QUEUE 0x9061003cu
#define BUS_START 0x1e000000u
#define UNIT_SIZE 0x80000u
struct slot { u32 handle,generation,live,opens; };
static const struct {u32 unit,bus,bytes;} pool_layout[]={
    {0x63a,BUS_START,UNIT_SIZE},{0x63a,BUS_START+UNIT_SIZE,UNIT_SIZE},
#ifdef R5_CARD
    {0,0,0}, /* index 2 is the dedicated LIRO lease, see PANEL_ID */
    /* ILCE-7RM5 CP DmmCfg.bin. ICDT copies to the remote BAR, away
       from LIRO scanout, not to a local CPU media buffer. */
    {0x1d9,0xe0e00000,0x64000},{0x1da,0xe0e64000,0xc800},{0x1db,0xe0e71000,0xd100},
    /* Sony stillplay: foreground and read-ahead each request a pair
       of YC pixels and a page of metadata at +30c04d8. */
#define YC8_PAIR(i) {0x50b3f,BUS_START+0x100000+(i)*0x4fb000,0x4fb000}, \
                    {0xe0b00,BUS_START+0x1f00000+(i)*0x1000,0xf80}
    YC8_PAIR(0),YC8_PAIR(1),YC8_PAIR(2),YC8_PAIR(3),YC8_PAIR(4),YC8_PAIR(5),
#undef YC8_PAIR
    /* Two physical banks. DmmCfg.bin 54e and 54f describe alternative
       views of a bank. The allocator below forbids concurrent aliases. */
    {0x40c,JPEG_BUS8,0x4fb000},{0x40c,JPEG_BUS8+JPEG_BANK8,0x4fb000},
    {0x40d,JPEG_BUS8,JPEG_BANK8},{0x40d,JPEG_BUS8+JPEG_BANK8,JPEG_BANK8},
#endif
};
enum { POOL_COUNT=sizeof(pool_layout)/sizeof(pool_layout[0]) };
static struct slot slots[POOL_COUNT];
#ifdef R5_CARD
static int jpeg_unit8(u32 unit){return unit==0x40c||unit==0x40d;}
static int bank_busy8(u32 k){
    if(!jpeg_unit8(pool_layout[k].unit))return 0;
    for(u32 i=0;i<POOL_COUNT;i++)
        if(slots[i].live && pool_layout[i].bus==pool_layout[k].bus)return 1;
    return 0;
}
#endif
static int pool_request(struct response *r,u32 dest,u32 src,const u8 *p,u32 len){
    if(dest!=POOL_QUEUE||len!=40||get32(p)>0xffff||(src&0x70000000u)||!(src&0x7fffu))return 0;
    const u32 op=get32(p),unit=get32(p+4),h=get32(p+8),opt=get32(p+20)>>16;
    r->op=op;
    if(op==0x18){
        if(unit!=0x50b58 || (src&0xfffff000u)!=0x81cf6000u)return 0;
        for(u32 i=8;i<40;i++)if(p[i])return -69;
        /* Boot query only, no lease. appFw+356fe64 reads +16. CP DmmCfg
           at 96b4 -> f0 -> size at 4e90, checked by launch.py. */
        r->w[0]=0x8018;r->w[1]=get32(p+20)<<16;r->w[4]=0x09600000u;
        r->n=40;return 1;
    }
    int open24=0,close25=0,known=0;
#ifdef R5_CARD
    /* dmm.ko +52d8 and +50d0. The AP SDF worker has its own 283
       queue group, distinct from the AppFw 1cf group. Match its
       return cookie and enforce the handle generation on both. */
    int sdf=(src&0xfffff000u)==0x82836000u && (src&0xfffu);
    int local=(src&0xfffff000u)==0x81cf6000u;
    open24=op==0x24 && (local||sdf) && (!opt||opt==4);
    close25=op==0x25 && (local||sdf);
    r->w[1]=get32(p+20)<<16;
#endif
    if(op!=0x20&&op!=0x21&&op!=0x22&&op!=0x23&&op!=0x2a&&!open24&&!close25)return 0;
    if(op==0x20){
        for(unsigned i=0;i<POOL_COUNT;i++)known|=pool_layout[i].bytes && unit==pool_layout[i].unit;
        int valid=(src&0xfffff000u)==0x81cf6000u && get32(p+12)==0xffffffffu;
#ifdef R5_CARD
        valid|=sdf && jpeg_unit8(unit) && opt==1;
#endif
        if(!known||h!=0||!valid)return -40;
    }
    u32 index=h&1023u;
    int rc=0;
    r->n=40;
    r->w[3]=op==0x20?0xffffffffu:h;
    if(op==0x20){
        if(opt>1)rc=-4;
        else{
            for(index=0;index<POOL_COUNT;index++){
                if(slots[index].live||pool_layout[index].unit!=unit)continue;
#ifdef R5_CARD
                if(bank_busy8(index))continue;
#endif
                break;
            }
            if(index>=POOL_COUNT)rc=-0x201;
            else{
                struct slot *s=slots+index;
                s->generation=s->generation%31u+1;
                s->handle=0x8000u|(s->generation<<10)|index;
                s->opens=opt;s->live=1;
                r->w[3]=s->handle;
            }
        }
    }else if(index>=POOL_COUNT)rc=-0x105;
#ifdef R5_CARD
    /* A structurally valid SDF open following a failed allocation
       still needs a reply. Never grant access to a different unit. */
    else if(sdf && (open24||close25) && pool_layout[index].unit!=0x50b3f &&
            !jpeg_unit8(pool_layout[index].unit))rc=-0x105;
#endif
    else if(!slots[index].generation||slots[index].handle!=h)rc=-0x205;
    else if(!slots[index].live)rc=-1;
    else{
        struct slot *s=slots+index;
        if(open24){
            if(s->opens==255)rc=-1;
            else s->opens++;
        }else if(op==0x21){
#ifdef R5_CARD
            r->w[4]=unit;
            if(!opt){} /* +59e8 share without mapping */
            else
#endif
            if(opt>1)rc=-4;
            else if(s->opens==255)rc=-1;
            else s->opens++;
        }else if(op==0x22||close25){
            if(opt&&!close25)rc=-4;
            else if(s->opens)s->opens--;
            else rc=1;
        }else if(op==0x23){
            if(opt!=0&&opt!=2)rc=-4;
            else{
                if(opt==2&&s->opens)s->opens--;
                rc=s->opens?3:0;
                s->live=0;s->opens=0;
            }
        }
    }
    if(!rc&&((op==0x20&&opt==1)||op==0x21||op==0x2a||open24)){
        r->w[2]=1;
        r->w[6]=pool_layout[index].bus;
        r->w[8]=pool_layout[index].bytes;
    }
    int converted=rc==-0x201?-1:((rc==-0x105||rc==-0x205)?-5:rc);
    r->w[0]=0x8000u|op|((u32)converted<<16);
    r->w[2]|=(u32)rc<<16;
    return 1;
}
