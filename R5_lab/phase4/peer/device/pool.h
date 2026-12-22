/* SPDX-License-Identifier: GPL-2.0-only
 * Ephemeral DMM unit 0x63a. Two distinct 0x700 extents in reserved virtual DDR.
 * CPU 0x41e000000 -> bus 0x1e000000. No raw access or external DMA.
 */
#define POOL_QUEUE 0x9061003cu
#define BUS_START 0x1e000000u
#define UNIT_SIZE 0x80000u
struct slot { u32 handle,generation,live,opens; };
static struct slot slots[2];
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
    if(op!=0x20&&op!=0x21&&op!=0x22&&op!=0x23&&op!=0x2a)return 0;
    if(op==0x20 && (unit!=0x63a || h!=0 || get32(p+12)!=0xffffffffu || (src&0xfffff000u)!=0x81cf6000u))return -40;
    u32 index=h&1023u;
    int rc=0;
    r->n=40;
    r->w[3]=op==0x20?0xffffffffu:h;
    if(op==0x20){
        if(opt>1)rc=-4;
        else{
            for(index=0;index<2&&slots[index].live;index++){}
            if(index>=2)rc=-0x201;
            else{
                struct slot *s=slots+index;
                s->generation=s->generation%31u+1;
                s->handle=0x8000u|(s->generation<<10)|index;
                s->opens=opt;s->live=1;
                r->w[3]=s->handle;
            }
        }
    }else if(index>=2)rc=-0x105;
    else if(!slots[index].generation||slots[index].handle!=h)rc=-0x205;
    else if(!slots[index].live)rc=-1;
    else{
        struct slot *s=slots+index;
        if(op==0x21){
            if(opt>1)rc=-4;
            else if(s->opens==255)rc=-1;
            else s->opens++;
        }else if(op==0x22){
            if(opt)rc=-4;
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
    if(!rc&&((op==0x20&&opt==1)||op==0x21||op==0x2a)){
        r->w[2]=1;
        r->w[6]=BUS_START+index*UNIT_SIZE;
        r->w[8]=UNIT_SIZE;
    }
    int converted=rc==-0x201?-1:((rc==-0x105||rc==-0x205)?-5:rc);
    r->w[0]=0x8000u|op|((u32)converted<<16);
    r->w[2]|=(u32)rc<<16;
    return 1;
}
