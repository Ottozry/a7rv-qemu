/* Cold, idle, RAM-only guest. A message model, no updater or CP code execution. */
#ifndef R5_PEER_H
#define R5_PEER_H
#include <stdint.h>
#include <string.h>
struct request { uint32_t src,dst,cmd,bytes,hits; };
struct answer { uint32_t src,dst,bytes,words[8]; };
enum result { IGNORE=0, IDLE_CLOSE=1 };
static enum result plan(const struct request *r,struct answer *a,int idle,int seen){
    memset(a,0,sizeof *a);
    if(!idle || seen || r->hits!=1 || r->dst!=0x912503d0U ||
       r->cmd!=4 || r->bytes!=8 || (r->src&0xfffff000U)!=0x811d6000U)return IGNORE;
    /* cmd=4 idle close. Match command, zero returned status from an idle peer.
       Route to the actual request source. Never infer a destination from AP logs. */
    a->src=r->dst;a->dst=r->src;a->bytes=8;
    a->words[0]=4;a->words[1]=0;
    return IDLE_CLOSE;
}
#endif
