/* SPDX-License-Identifier: GPL-2.0-only
 * R5: one local, volatile endpoint for the stock 4.00 pcie-if driver. */
#ifndef R5_MESSAGE_PEER_H
#define R5_MESSAGE_PEER_H
#include <stdint.h>
#include <stdio.h>
#define R5_LINK_BASE UINT64_C(0x403f80000)
#define R5_LINK_RAM 0x80000u
#define R5_LANE_SIZE 0x20000u
#define R5_RING_SIZE 62u
#define R5_LINK_PAYLOAD 0x4000u
#ifdef R5_CARD
/* 62 x 1792 + 16384 = 127488, bounded by the existing 128 KiB lane. */
#define R5_LINK_SLOT 0x700u
#define R5_TX_CAPACITY 0x800u
#define R5_HIST8 (R5_LINK_PAYLOAD+R5_LINK_SLOT*R5_RING_SIZE)
#elif defined(R5_LIVE)
#define R5_LINK_SLOT 256u
#define R5_TX_CAPACITY 256u
#else
#define R5_LINK_SLOT 128u
#define R5_TX_CAPACITY 64u
#endif
#define R5_CLASSES 1024u
struct r5_traffic {
    uint32_t destination,source,code,length,action;
    uint64_t hits,bytes;
};
struct r5_msg {
    uint64_t data;
    uint32_t size,destination,source;
    int32_t status;
    uint64_t sync;
};
struct r5_tx {
    struct r5_msg msg;
    uint8_t payload[R5_TX_CAPACITY];
};
struct r5_queue {
    uint32_t ap_read, cp_write, cp_free;
    unsigned accepted, released, pending, replies, retired;
    struct r5_tx tx[R5_RING_SIZE];
};
struct r5_peer {
    uint8_t *remote;
#ifdef R5_CARD
    uint8_t *yc;
#endif
    int (*read_ap)(uint64_t addr,void *bytes,uint32_t size);
    int (*post_ap)(uint64_t addr,const void *bytes,uint32_t size);
    uint32_t (*ticket)(void);
    void (*signal_ap)(unsigned channel);
    FILE *log;
    struct r5_queue queue[4];
    unsigned accepted,handled,skipped,negative,doorbells,stopped,raised[2],completed,presents;
    unsigned classes,overflow;
    struct r5_traffic traffic[R5_CLASSES];
};
int r5_peer_process(struct r5_peer *p,unsigned channel);
void r5_peer_totals(struct r5_peer *p);
#ifdef R5_LIVE
void r5_imaging_display(const uint8_t *packet);
void r5_imaging_attach(uint8_t *buf);
#ifdef R5_CARD
void r5_card_attach(uint8_t *buf);
#endif
void r5_imaging_mode(int key);
void r5_imaging_tick(struct r5_peer *p);
#endif
#endif
