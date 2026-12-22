/* SPDX-License-Identifier: GPL-2.0-or-later
 * The pinned AlphaPrism LZ77 decoder is included unmodified. Its header
 * contains the upstream copyright/provenance and stream format notes.
 * Here the last partial page can complete only at a chunk boundary. */
#ifndef R5_LDEC_STREAM_H
#define R5_LDEC_STREAM_H
#include "../reference/397cf29fbb9f26719e746aa5bb384d2c47fe715c/a6700-ldec-lz77.h.txt"
enum { R5_INPUT_LIMIT=8*1024*1024, R5_DECODE_LIMIT=16*1024*1024 };
static inline int r5_asset_in_ram(uint32_t a,size_t bytes){
    return bytes && a>=0x10200000 && a<0x1a000000 && bytes<=0x1a000000-a;
}
typedef struct {
    size_t used,made,cap;
} R5Stream;
static inline int r5_stream(R5Stream *state,const uint8_t *src,size_t len,uint8_t *dst){
    bool whole=false;
    if(!state->cap || state->cap>R5_DECODE_LIMIT || (state->cap&4095) ||
       len>R5_INPUT_LIMIT || len<state->used || state->made>state->cap)return -1;
    int rc=a6700_ldec_lz77_stream(src,len,dst,state->cap,&state->used,&state->made,&whole);
    if(rc || (state->made==state->cap&&!whole))return -1;
    return whole&&state->made>state->cap-4096;
}
#endif
