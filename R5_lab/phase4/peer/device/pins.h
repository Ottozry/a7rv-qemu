/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual data-flow endpoints. Keys are OSAL IDs and logical pin numbers.
 * No payload pointers, no video samples and no access to physical devices. */
#define R5_PINS 128
struct pin_key {u32 q,a,b,c;};
struct graph_pin {struct pin_key key;u32 link;};
static struct {struct graph_pin pin[R5_PINS];u32 n,queries,connects,disconnects;} graph;
static int graph_envelope(u32 q,u32 src,const u8 *p,u32 len){
    /* Pin numbers come from the AP topology. Recognise its specific
       Dataflow item, regardless of which CP graph node owns the port. */
    return q>=0x90000000u && q<0x93000000u && (src&0xfffff000u)==0x81cf6000u &&
       (len==48||len==64) && get32(p)==src && get32(p+4)==0xa0a0a0a0u &&
       (get32(p+24)&0xffffu)==0x1000 && (get32(p+28)>>16)==2;
}
static u32 pin_lookup(struct pin_key key,int create){
    for(u32 i=0;i<graph.n;i++){
        struct pin_key *v=&graph.pin[i].key;
        if(v->q==key.q&&v->a==key.a&&v->b==key.b&&v->c==key.c)return i+1;
    }
    if(!create||graph.n>=R5_PINS)return 0;
    graph.pin[graph.n++].key=key;
    return graph.n;
}
static int pins_request(struct response *r,u32 task,u32 dest,u32 src,const u8 *p,u32 len){
    if(!task || !graph_envelope(dest,src,p,len))return 0;
    u32 op=get32(p+24)>>16;
    if(op>2)return 0;
    if(len!=(op==1?64u:48u)||get32(p+4)!=0xa0a0a0a0u||get32(p+8)!=(len<<16|1u)||
       get32(p+12)!=24||get32(p+16)!=len||get32(p+28)!=(0x20000u+len-24))return -81;
    struct pin_key key={dest,get32(p+32),get32(p+36),get32(p+40)};
    if((op==1&&get32(p+44)!=dest)||(op!=1&&get32(p+44)))return -82;
    u32 id=pin_lookup(key,op==0);
    if(!id)return -83;
    struct graph_pin *a=&graph.pin[id-1];
    if(op==0){
        graph.queries++;
    }else if(op==1){
        struct pin_key other={get32(p+60),get32(p+48),get32(p+52),get32(p+56)};
        u32 j=pin_lookup(other,0);
        if(!j||id==j)return -84;
        struct graph_pin *b=&graph.pin[j-1];
        if((a->link&&a->link!=j)||(b->link&&b->link!=id))return -85;
        a->link=j;b->link=id;graph.connects++;
    }else{
        if(a->link)graph.pin[a->link-1].link=0;
        a->link=0;graph.disconnects++;
    }
    r->n=56;r->op=op;
    r->w[0]=0;r->w[1]=0xa0a0a0a0u;r->w[2]=0x380001u;
    r->w[3]=24;r->w[4]=56;r->w[5]=0;
    r->w[6]=0x80001000u|(op<<16);r->w[7]=0x20020u;
    r->w[8]=key.a;r->w[9]=key.b;r->w[10]=key.c;
    /* 3542d30 skips the connection only when both endpoints are connected. */
    r->w[11]=op?dest:!a->link;
    r->w[12]=op?0:dest;r->w[13]=0;
    return 1;
}
