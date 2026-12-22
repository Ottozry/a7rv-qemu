/* SPDX-License-Identifier: GPL-2.0-only
 * A test bus with distinct arrays, no mapping and no external devices. */
#include <assert.h>
#include <string.h>
#include "message-peer.h"

static uint8_t ap[R5_LINK_RAM],remote[R5_LINK_RAM],current[40];
static unsigned pulse[2],io;
static const uint64_t private_data=UINT64_C(0x404880000);
static int load(uint64_t a,void *b,uint32_t z)
{
    if(a!=private_data||z>sizeof(current))return 1;
    memcpy(b,current,z);
    return 0;
}
static int post(uint64_t a,const void *b,uint32_t z)
{
    assert((z==32||z==4)&&a>=R5_LINK_BASE&&a<=R5_LINK_BASE+sizeof(ap)-z);
    assert(((a-R5_LINK_BASE)%R5_LANE_SIZE)+z<=0x3cec);
    memcpy(ap+(a-R5_LINK_BASE),b,z);
    io++;
    return 0;
}
static uint32_t ticket(void){return 0x72560000;}
static void edge(unsigned c){assert(c<2);pulse[c]++;}
static struct r5_peer p={.remote=remote,.read_ap=load,.post_ap=post,.signal_ap=edge,.ticket=ticket};
static unsigned addr(unsigned i){return 0x400*((i+1)/8)+0x20*((i+1)%8);}
static void put(uint8_t *where,uint32_t value){memcpy(where,&value,4);}
static uint32_t get(uint8_t *where){uint32_t x;memcpy(&x,where,4);return x;}
static void queue(unsigned lane,unsigned pos,const struct r5_msg *m)
{
    uint8_t *dst=remote+lane*R5_LANE_SIZE+0x2000;
    memcpy(dst+addr(pos),m,32);
    put(dst+4,(pos+1)%62);
    put(dst+0x1ce8,1);
}
int main(void)
{
    p.log=tmpfile();
    assert(p.log);
    assert(r5_peer_process(&p,2)<0 && r5_peer_process(&p,0)==0 && !io);
    struct r5_msg msg={private_data,8,0x912503d0,0x811d6194,1,0};
    put(current,4);
    for(unsigned i=0;i<130;i++){
        unsigned idx=i%62;
        queue(0,idx,&msg);
        assert(r5_peer_process(&p,0)==1 && p.queue[0].pending==1 && pulse[0]==i+1);
        struct r5_msg rx,ack;
        memcpy(&ack,ap+addr(idx),32);
        memcpy(&rx,ap+0x2000+addr(idx),32);
        assert(ack.data==msg.data&&!ack.status&&ack.destination==msg.destination);
        assert(rx.destination==msg.source&&rx.source==msg.destination&&rx.size==8&&!rx.sync);
        assert(rx.data==R5_LINK_BASE+R5_LINK_PAYLOAD+idx*R5_LINK_SLOT);
        assert(get(remote+(rx.data-R5_LINK_BASE))==4 && get(remote+(rx.data-R5_LINK_BASE)+4)==0);
        assert(get(ap+4)==(idx+1)%62 && get(ap+0x2004)==get(ap+4));
        assert(get(ap+0x1ce8)==1 && get(ap+0x3ce8)==1);
        rx.status=0;
        memcpy(remote+addr(idx),&rx,32);
        put(remote+4,(idx+1)%62);
        put(remote+0x1ce8,1);
        assert(r5_peer_process(&p,0)==0 && !p.queue[0].pending && !get(remote+0x1ce8));
    }
    assert(p.accepted==130 && p.completed==130 && p.handled==130 && !p.skipped);
    assert(p.classes==1 && !p.overflow && p.traffic[0].hits==130 && p.traffic[0].action==2);
    msg.destination=0x90999999;
    queue(2,0,&msg);
    queue(2,1,&msg);
    assert(r5_peer_process(&p,1)==2 && p.skipped==2 && p.handled==130 && pulse[1]==1);
    assert(!p.queue[2].pending && p.queue[2].released==2);
    msg.sync=1;
    queue(1,0,&msg);
    assert(r5_peer_process(&p,0)==1);
    assert((int32_t)get(ap+R5_LANE_SIZE+32+20)==-1024);
    assert(p.classes==3 && p.traffic[1].action==0 && p.traffic[1].hits==2 && p.traffic[2].action==3);
    msg.sync=0;
    msg.destination=0x912503d0;
    queue(2,2,&msg);
    assert(r5_peer_process(&p,1)==1 && p.queue[2].pending==1);
    put(remote+2*R5_LANE_SIZE+4,1);
    assert(r5_peer_process(&p,1)<0 && p.stopped==12);
    unsigned saved=io;
    assert(r5_peer_process(&p,1)<0 && io==saved);
    struct r5_peer other={.remote=remote,.log=p.log,.read_ap=load,.post_ap=post,.signal_ap=edge,.ticket=ticket};
    memset(remote,0,sizeof(remote));
    put(remote+0x2004,62);
    assert(r5_peer_process(&other,0)<0 && other.stopped==31 && io==saved);
    r5_peer_totals(&p);
    fclose(p.log);
    puts("PASS two wraps, command 4, wrong receipt, queue bounds, priorities and one-way notifications");
    return 0;
}
