/* SPDX-License-Identifier: GPL-2.0-only
 * R5 DataflowInfraFramework, single item in a 24-byte envelope. */
#define VDF_SERVICE 0x9059000eu
static struct {u32 writes; u8 timecode[20],setting[8];} vdf;
static int vdf_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||len<32||len>384||(src&0xfffff000u)!=0x81cf6000u||get32(p)!=src)return 0;
    u32 id=get32(p+24);
    r->op=id>>16;
    if(id==0x020b2001u){
        if(len!=40||get32(p+8)!=(1u|len<<16)||get32(p+12)!=24||get32(p+16)!=len||
           get32(p+28)!=0x10010u)return -53;
        for(u32 i=0;i<8;i++)vdf.setting[i]=p[32+i];
        r->n=0;return 1; /* 352384c followed by queue deletion */
    }
    if(id!=0x02052001u)return 0;
    if(len!=52||get32(p+8)!=(1u|len<<16)||get32(p+12)!=24||get32(p+16)!=len||
       get32(p+28)!=0x0001001cu)return -51;
    if(p[32]!=1||p[33]||p[40]>1)return -52;
    for(u32 i=0;i<20;i++)vdf.timecode[i]=p[32+i];
    ++vdf.writes;
    r->n=36;r->w[0]=0;r->w[1]=0xa0a0a0a0u;r->w[2]=1u|(36u<<16);
    r->w[3]=24;r->w[4]=36;r->w[5]=0;
    r->w[6]=0x12052001u;r->w[7]=0x0001000cu;r->w[8]=0;
    return 1;
}
