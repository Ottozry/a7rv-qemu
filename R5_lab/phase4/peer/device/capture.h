/* SPDX-License-Identifier: GPL-2.0-only
 * R5 ARM64 guest. No images and no physical address dereference. One opaque
 * table ID is exchanged by libmpr and this model. Only the table owns bytes.
 */
#define CAP_CTL 0x9004015eu
#define CAP_DATA 0x92850750u
#define CAP_CLIENT 0x8285074fu
#define CAP_ID_LO 0x00000000u
#define CAP_ID_HI 0x00000005u
struct cap_table {
    u32 header[5];
    u8 items[1024][16];
};
_Static_assert(sizeof(struct cap_table)==0x4014,"R5 capture table");
struct cap_model {
    struct cap_table table;
    u32 active,owner,ready,writes,reads;
};
static struct cap_model camera;
static int capture_request(struct cap_model *s,struct response *r,
                           u32 task,u32 dest,u32 src,const u8 *p,u32 len){
    if(dest==CAP_CTL){
        if(!task || (src&0xfffff000u)!=0x80306000u || len!=24 || get32(p))return -1;
        const u32 op=get32(p+4);
        r->op=op;
        for(u32 i=8;i<24;i++)if(p[i])return -2;
        r->n=8;
        switch(op){
        case 0x1000:
            s->active=1;
            r->n=16;
            r->w[2]=CAP_ID_LO;
            r->w[3]=CAP_ID_HI;
            break;
        case 0x1001:
            if(!s->active||s->owner)return -3;
            s->owner=task;
            break;
        case 0x1002:
            if(!s->active||task!=s->owner)return -4;
            s->owner=0;
            break;
        case 0x1003:
            if(s->owner||!s->active||s->table.header[0]!=1024||!s->writes)return -5;
            s->ready=1;
            r->n=0; /* init complete is a one-way notification */
            return 1;
#ifdef R5_CARD
        case 0x1005:
            /* libmpr +133be0, MakeResumeCapIdTbl. Both 1003 and
               1005 skip the reply wait at +133988. The table remains
               leased until the subsequent update of its cursors. */
            if(!s->active)return -5;
            r->n=0;
            return 1;
#endif
        default:return -6;
        }
        r->w[0]=1;
        r->w[1]=op;
        return 1;
    }
    if(dest!=CAP_DATA)return 0;
    if(!task||src!=CAP_CLIENT||len<16||len>4096||!s->active||
       get32(p)!=CAP_ID_LO||get32(p+4)!=CAP_ID_HI)return -7;
    if(s->owner&&s->owner!=task)return -8;
    r->op=get32(p+8);
    struct cap_table *t=&s->table;
    if(r->op==1||r->op==3){
        if(len!=4096)return -9;
        u32 h[5];
        for(u32 i=0;i<5;i++)h[i]=get32(p+16+4*i);
        if(h[0]!=1024 || h[1]>1023 || h[2]>1023 || h[3]>1023)return -10;
        if(r->op==3){
            u32 slice=get32(p+12), first=slice&65535, last=slice>>16;
            u32 count=1+((last-first)&1023);
            if(first>1023||last>1023||count>(len-36)/16||!s->ready)return -11;
            for(u32 i=0;i<count;i++)
                for(u32 j=0;j<16;j++)t->items[(first+i)&1023][j]=p[36+16*i+j];
            /* The producer cannot move the reader's cursor. */
            h[1]=t->header[1];
        }else if(get32(p+12))return -12;
        for(u32 i=0;i<5;i++)t->header[i]=h[i];
        s->writes++;
    }else if(r->op==2 && len==16 && !get32(p+12) && s->writes){
        s->reads++;
    }else return -13;
    for(u32 i=0;i<5;i++)r->w[i]=t->header[i];
    r->w[5]=0;
    r->n=24;
    return 1;
}
