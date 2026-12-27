/* SPDX-License-Identifier: GPL-2.0-only
 * CP table 1115490 has one (common,channel,index) tuple per port.
 * 0x80 stride. Only the observed layouts are enabled by the parent.
 * Hardware control/descriptor registers, no pixel or DMA completion.
 */
#ifndef R5_V9B_AIF_INC
#define R5_V9B_AIF_INC
typedef struct {
    uint32_t common[7];
    uint32_t channel[8][32];
    unsigned arms;
} AifB;
static bool aif_access_b(AifB *s,unsigned base,unsigned ways,unsigned off,uint64_t *v,bool wr)
{
    if((off&3) || ways>8)return false;
    if(off<0x20){
        if(off>0x18 || (off&4))return false;
        uint32_t *x=&s->common[off>>2];
        if(!wr)*v=*x;
        else if(off&8)*x=*v; /* b29f32, b29fc8 enable */
        else *x&=~*v; /* b29f98, b2a02e W1C */
        return true;
    }
    if(off<0x200 || off>=0x200+ways*128)return false;
    unsigned i=(off-0x200)/128,k=off&127;
    /* 4ef650 samples mode bits 19:18. b29d44/b29e7a program
     * word C, base (18), pitch (20) and extent (24), read by b29ea6. */
    if(k==0x1c && wr)return false;
    if(!(k<=0xc || (k>=0x14 && k<=0x44)) &&
       !(k>=0x50 && k<=0x6c))return false;
    uint32_t *c=s->channel[i];
    if(!wr){*v=c[k/4];return true;}
    if(k==4){
        if(*v&(1u<<30)){
            c[0]&=~1u; /* b2a124 stop */
            c[1]=0;
        }
        c[1]=(c[1]&(1u<<31))|(*v&1);
    }else if(k==8){
        if(*v>>31)c[2]=0;
    }else{
        c[k/4]=*v;
        if(!k && (*v&1) && (++s->arms<=32 || !(s->arms&(s->arms-1))))
            fprintf(stderr,"R5CP9 AIF arm base=%x i=%u value=%x desc=%x,%x,%x,%x,%x addr=%x,%x,%x,%x size=%x n=%u time=%"PRId64"\n",
                    base,i,c[0],c[3],c[6],c[7],c[8],c[9],c[10],c[12],c[14],c[16],c[24],s->arms,now9());
    }
    return true;
}
#endif
