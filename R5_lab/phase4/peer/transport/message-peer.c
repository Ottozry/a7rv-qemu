/* SPDX-License-Identifier: GPL-2.0-only
 * No guest kernel code in this file. The endpoint consumes the 32-byte
 * descriptors actually delivered by the stock pcie-if DMA channel.
 * The virtual AP and remote PCI domains intentionally use equal offsets.
 * Handshake, message receipt, and a business reply are distinct events.
 */
#include "message-peer.h"
#include <inttypes.h>
#include <stdbool.h>
#include <string.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define DEVICE_TEST 1
#define R5_IMAGER 1
#define R5_BACKGROUND 1
#define R5_PANEL_CP 1
#define R5_PANEL_HANDLE 1
#ifndef R5_LIRO_DISPLAY
#define R5_LIRO_DISPLAY 1
#endif
#include "../device/service.h"
#include "../device/record.h"
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error This host interface requires little-endian scalar fields
#endif
_Static_assert(sizeof(struct r5_msg)==32,"4.00 pcie-if queue");
enum { R5_AP_DONE=0x1ce8, R5_AP_INPUT=0x3ce8, R5_AP_RX=0x2000 };
static struct r5_reader record_owner;
#ifdef R5_LIVE
#include "imager-state.h"
#endif

static unsigned next_slot(unsigned i)
{
    return (i+1)%R5_RING_SIZE;
}
static unsigned offset(unsigned i)
{
    /* Rows have 8 usable descriptors, at a 1024-byte stride.
     * The first descriptor holds the ring positions. */
    unsigned k=i+1;
    return (k/8)*1024 + (k%8)*32;
}
static int malformed(struct r5_peer *p,unsigned lane,unsigned code)
{
    p->stopped=code;
    fprintf(p->log,"LINK_ERROR lane=%u reason=%u count=%u\n",lane,code,p->accepted);
    return -1;
}
static int complete_reply(struct r5_peer *p,unsigned lane)
{
    struct r5_queue *q=&p->queue[lane];
    uint8_t *base=p->remote+lane*R5_LANE_SIZE;
    uint32_t top=get32(base+4);
    if(top>=R5_RING_SIZE)return malformed(p,lane,11);
    while(q->cp_free!=top){
        struct r5_msg got;
        memcpy(&got,base+offset(q->cp_free),sizeof(got));
        struct r5_tx *sent=&q->tx[q->cp_free];
        if(!q->pending||sent->msg.data!=got.data||sent->msg.size!=got.size||
           sent->msg.destination!=got.destination||sent->msg.source!=got.source){
            fprintf(p->log,"LINK_MISMATCH index=%u expected=%"PRIx64"/%x/%x/%x got=%"PRIx64"/%x/%x/%x\n",
                q->cp_free,sent->msg.data,sent->msg.size,sent->msg.destination,sent->msg.source,
                got.data,got.size,got.destination,got.source);
            return malformed(p,lane,12);
        }
        if(q->retired<32||got.status||q->retired%512==0)
            fprintf(p->log,"LINK_RETIRED n=%u lane=%u i=%u dst=%x src=%x rc=%d\n",
                    q->retired+1,lane,q->cp_free,got.destination,got.source,got.status);
        if(got.status)p->negative++;
#ifdef R5_LIVE
        cp_retired(p,sent,got.status);
#endif
        q->retired++;
        q->cp_free=next_slot(q->cp_free);
        q->pending--;
        p->completed++;
    }
    memset(base+R5_AP_DONE,0,4);
    return 0;
}

/* There is no process id on the wire. Retain state per physical service
 * on this single-AP endpoint, and check the original request fields for
 * each temporary client. No guest pointers are used as identities. */
static uint32_t owner(const struct r5_msg *m)
{
    if(m->destination==CAP_CTL || m->destination==CAP_DATA)return CAP_CTL;
    if(m->destination==PANEL_REMOTE || (m->destination==POOL_QUEUE &&
           (m->source&0xfffff000u)==0x82826000u))return PANEL_REMOTE;
    return m->destination;
}
/* Aggregate the message shapes. Save no buffers or guest addresses.
 * Normalize dynamic client queue numbers, retain fixed service names. */
static void classify(struct r5_peer *p,const struct r5_msg *m,uint32_t op,unsigned action)
{
    uint32_t src=m->source;
    if((src&0x7000)==0x6000)src&=0xfffff000;
    for(unsigned i=0;i<=p->classes;i++){
        if(i==R5_CLASSES){p->overflow++;return;}
        struct r5_traffic *v=&p->traffic[i];
        if(i==p->classes){
            *v=(struct r5_traffic){m->destination,src,op,m->size,action,0,0};
            p->classes++;
        }
        if(v->destination==m->destination && v->source==src && v->code==op &&
           v->length==m->size && v->action==action){
            v->hits++;v->bytes+=m->size;return;
        }
    }
}
static int answer(struct r5_peer *p,unsigned lane,const struct r5_msg *m,struct response *reply)
{
    uint8_t data[4096]={0};
    unsigned seq=p->accepted;
    if(m->size>sizeof(data)){classify(p,m,0,4);return 0;}
    if(m->size && p->read_ap(m->data,data,m->size))return malformed(p,lane,18);
    uint32_t op=m->size>=4?get32(data):0;
    if(seq<=40||seq%1024==0||m->destination==IDLE_QUEUE||m->destination==CP_BACKUP_Q)
        fprintf(p->log,"LINK_PACKET n=%u lane=%u dst=%x src=%x len=%u first=%x sync=%d\n",
                seq,lane,m->destination,m->source,m->size,op,!!m->sync);
    if(m->sync || (lane&1)){classify(p,m,op,3);return 0;}
    int rc=business(reply,owner(m),m->destination,m->source,data,m->size);
#ifdef R5_LIVE
    rc=cp_accept(p,m,data,op,rc,reply);
#endif
    p->presents=r5_panel.presents;
    if(rc==1 && m->destination==CP_BACKUP_Q && reply->n==40 && reply->op==0x30){
        unsigned phase=reply->w[8],ticket=p->ticket();
        reply->w[1]=(uint32_t)r5_record_result(&record_owner,owner(m),phase,ticket);
        if(!reply->w[1] && phase==3)reply->w[8]=1;
        fprintf(p->log,"LINK_SNAPSHOT phase=%u ticket=%x status=%d\n",phase,ticket,(int32_t)reply->w[1]);
    }
    classify(p,m,op,rc>0?(reply->n?2:1):0);
    if(rc>0){
        p->handled++;
        if(p->handled<=200 || m->destination==IDLE_QUEUE ||
            (m->destination!=PANEL_REMOTE && m->destination!=POOL_QUEUE &&
             m->destination!=0x9088076bu) || p->handled%512==0)
            fprintf(p->log,"LINK_SERVICE n=%u lane=%u dst=%x src=%x op=%x sent=%u reply=%u ready=%u presents=%u\n",
                    seq,lane,m->destination,m->source,reply->op,m->size,reply->n,camera.ready,r5_panel.presents);
        return 1;
    }
    if(rc<0)fprintf(p->log,"LINK_DECLINED n=%u dst=%x src=%x rc=%d\n",seq,m->destination,m->source,rc);
    return 0;
}

static int post_response(struct r5_peer *p,unsigned lane,const struct r5_msg *msg,const struct response *reply)
{
    struct r5_queue *q=&p->queue[lane];
    uint64_t addr=R5_LINK_BASE+lane*R5_LANE_SIZE;
    unsigned index=q->cp_write;
    uint32_t one=1;
    if(q->pending>=R5_RING_SIZE-1||reply->n>sizeof(reply->w)||!reply->n||
       (msg->source&0x70000000u)||!(msg->source&0x7fffu))return malformed(p,lane,21);
    unsigned off=R5_LINK_PAYLOAD+index*R5_LINK_SLOT;
    struct r5_tx *r=&q->tx[index];
    r->msg=(struct r5_msg){addr+off,reply->n,msg->source,msg->destination,1,0};
    memcpy(r->payload,reply->w,reply->n);
    memcpy(p->remote+lane*R5_LANE_SIZE+off,r->payload,reply->n);
    q->cp_write=next_slot(index);
    if(p->post_ap(addr+R5_AP_RX+offset(index),&r->msg,32)||
       p->post_ap(addr+R5_AP_RX+4,&q->cp_write,4)||p->post_ap(addr+R5_AP_INPUT,&one,4))
        return malformed(p,lane,22);
    q->pending++;
    q->replies++;
    return 0;
}

#ifdef R5_LIVE
#include "imager-tick.h"
#endif
static int consume(struct r5_peer *p,unsigned lane)
{
    struct r5_queue *q=&p->queue[lane];
    uint8_t *base=p->remote+lane*R5_LANE_SIZE;
    uint64_t addr=R5_LINK_BASE+lane*R5_LANE_SIZE;
    uint32_t top=get32(base+R5_AP_RX+4);
    if(top>=R5_RING_SIZE)return malformed(p,lane,31);
    int n=0;
    while(q->ap_read!=top){
        struct r5_msg m;
        struct response r={0};
        unsigned i=q->ap_read;
        memcpy(&m,base+R5_AP_RX+offset(i),sizeof(m));
        if(!m.data || m.size>0x100000)return malformed(p,lane,32);
        q->accepted++;
        p->accepted++;
        int handled=answer(p,lane,&m,&r);
        if(handled<0)return -1;
        if(!handled)p->skipped++;
        /* This completion only lets the original client free a message.
         * Unimplemented asynchronous notifications have no reply. */
        m.status=(lane&1)||m.sync?-1024:0;
        q->ap_read=next_slot(i);
        uint32_t one=1;
        if(p->post_ap(addr+offset(i),&m,32)||p->post_ap(addr+4,&q->ap_read,4)||
           p->post_ap(addr+R5_AP_DONE,&one,4))return malformed(p,lane,33);
        q->released++;
        if(handled && r.n && post_response(p,lane,&m,&r))return -1;
        n++;
    }
    memset(base+R5_AP_INPUT,0,4);
    return n;
}

int r5_peer_process(struct r5_peer *p,unsigned channel)
{
    if(!p||!p->remote||!p->log||!p->read_ap||!p->post_ap||!p->ticket||
       !p->signal_ap||channel>1||p->stopped)return -1;
    ++p->doorbells;
    int n=0;
    for(unsigned k=0;k<2;k++){
        unsigned lane=2*channel+k;
        if(complete_reply(p,lane))return -1;
        int v=consume(p,lane);
        if(v<0)return -1;
        n+=v;
    }
    if(n){
        p->raised[channel]++;
        p->signal_ap(channel);
    }
    return n;
}
void r5_peer_totals(struct r5_peer *p)
{
    if(!p||!p->log)return;
#ifdef R5_LIVE
    fprintf(p->log,"IM_DISPLAY packets=%u changes=%u meter=%u\n",lv.packets,lv.mp_changes,lv.meter_events);
    fprintf(p->log,"IM_SUM sent=%u ack=%u ap_read=%u fail=%u frames=%u commits=%u params=%u turns=%u drops=%u warnings=%u pending=%u\n",
        cp.transmitted,cp.ack,lv.received,cp.fail,cp.frames,lv.presented,lv.params,lv.turns,
        lv.mem?((uint32_t *)(lv.mem+0x300000))[2]:0,lv.warnings,cp.pending);
#endif
    for(unsigned i=0;i<p->classes;i++){
        const struct r5_traffic *c=&p->traffic[i];
        fprintf(p->log,"LINK_CLASS dst=%x src=%x first=%x n=%u action=%u hits=%"PRIu64" bytes=%"PRIu64"\n",
            c->destination,c->source,c->code,c->length,c->action,c->hits,c->bytes);
    }
    fprintf(p->log,"LINK_DISTRIBUTION groups=%u overflow=%u\n",p->classes,p->overflow);
    fprintf(p->log,"LINK_SUM accepted=%u handled=%u unmodeled=%u done=%u negative=%u bells=%u irq=%u/%u presents=%u stopped=%u\n",
            p->accepted,p->handled,p->skipped,p->completed,p->negative,p->doorbells,p->raised[0],
            p->raised[1],r5_panel.presents,p->stopped);
    for(unsigned i=0;i<4;i++){
        struct r5_queue *q=&p->queue[i];
        fprintf(p->log,"LINK_LANE lane=%u accepted=%u released=%u replies=%u retired=%u pending=%u\n",
                i,q->accepted,q->released,q->replies,q->retired,q->pending);
    }
}
