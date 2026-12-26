/* SPDX-License-Identifier: GPL-2.0-or-later
 * Passive tap for ICDT channel 5 in this single-endpoint VM. Compare the
 * stream that the guest driver actually posted with a separate PCI read.
 * Never signal an interrupt or modify the copy result here. */
typedef struct {
    uint8_t *tx;
    uint64_t first,last,base;
    size_t size,limit;
    unsigned seq,fragmented;
    bool bad;
} R5Scan;
#define R5_SCAN_LIMIT 0x154375u
#define R5_SCAN_PCI 0xe0000000ULL
#ifdef R5_CARD
#include "limits8.h"
void r5_sdf_input(uint64_t base,const uint8_t *data,size_t size);
#endif
void r5_panel_report(unsigned seq,uint64_t source,unsigned parts,size_t size,
                     bool good,unsigned result,unsigned entries,const uint8_t *readback);
static void r5_scan_begin(R5Scan *s){
    unsigned seq=s->seq+1;
    *s=(R5Scan){.tx=g_malloc(R5_SCAN_LIMIT),.seq=seq,.base=R5_SCAN_PCI,.limit=R5_SCAN_LIMIT};
}
static void r5_scan_chunk(R5Scan *s,uint64_t address,const void *bytes,size_t n){
#ifdef R5_CARD
    /* Mode changes share ICDT channel 5 with LIRO. Validate each DMM
       transfer independently; a short image table is not an LCD frame. */
    if(!s->size && !s->bad){
        uint64_t start=address<JPEG_BUS8+JPEG_BANK8?JPEG_BUS8:JPEG_BUS8+JPEG_BANK8;
        if(address>=start && address<start+JPEG_CAP8){
            s->base=address;s->limit=start+JPEG_CAP8-address;
            s->tx=g_realloc(s->tx,s->limit);
        }else switch(address){
        case 0xe0e00000: s->base=address;s->limit=0x64000;break;
        case 0xe0e64000: s->base=address;s->limit=0xc800;break;
        case 0xe0e71000: s->base=address;s->limit=0xd100;break;
        }
    }
#endif
    if(s->bad||address!=s->base+s->size||!n||n>s->limit-s->size){
        s->bad=true;
        return;
    }
    if(!s->size)s->first=s->last;
    if(s->first+s->size!=s->last)++s->fragmented;
    memcpy(s->tx+s->size,bytes,n);
    s->size+=n;
}
static void r5_scan_end(R5Scan *s,AddressSpace *pci,
                        const struct sony_edma_outcome *out,int rc){
    g_autofree uint8_t *rx=g_malloc(s->size);
    bool ok=!s->bad && !rc && s->size && out->bytes==s->size &&
            out->result==SONY_EDMA_PAUSED && out->local_interrupt &&
            address_space_read(pci,s->base,MEMTXATTRS_UNSPECIFIED,rx,s->size)==MEMTX_OK &&
            !memcmp(rx,s->tx,s->size);
#ifdef R5_CARD
    if(s->base!=R5_SCAN_PCI){
        fprintf(stderr,"R5_DMM_DMA bar=%"PRIx64" bytes=%zu match=%u\n",s->base,s->size,ok);
        if(ok){
            if(s->base>=JPEG_BUS8 && s->base<JPEG_BUS8+2u*JPEG_BANK8)
                r5_sdf_input(s->base,rx,s->size);
            s->seq--;
            g_clear_pointer(&s->tx,g_free);
            return;
        }
    }
#endif
    r5_panel_report(s->seq,s->first,s->fragmented,s->size,ok,
                    (unsigned)out->result,out->entries,ok?rx:NULL);
    g_clear_pointer(&s->tx,g_free);
}
