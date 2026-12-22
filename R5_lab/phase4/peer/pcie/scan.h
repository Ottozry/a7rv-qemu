/* SPDX-License-Identifier: GPL-2.0-or-later
 * Passive tap for ICDT channel 5 in this single-endpoint VM. Compare the
 * stream that the guest driver actually posted with a separate PCI read.
 * Never signal an interrupt or modify the copy result here. */
typedef struct {
    uint8_t *tx;
    uint64_t first,last;
    size_t size;
    unsigned seq,fragmented;
    bool bad;
} R5Scan;
#define R5_SCAN_LIMIT 0x154375u
#define R5_SCAN_PCI 0xe0000000ULL
void r5_panel_report(unsigned seq,uint64_t source,unsigned parts,size_t size,
                     bool good,unsigned result,unsigned entries,const uint8_t *readback);
static void r5_scan_begin(R5Scan *s){
    unsigned seq=s->seq+1;
    *s=(R5Scan){.tx=g_malloc(R5_SCAN_LIMIT),.seq=seq};
}
static void r5_scan_chunk(R5Scan *s,uint64_t address,const void *bytes,size_t n){
    if(s->bad||address!=R5_SCAN_PCI+s->size||!n||n>R5_SCAN_LIMIT-s->size){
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
            address_space_read(pci,R5_SCAN_PCI,MEMTXATTRS_UNSPECIFIED,rx,s->size)==MEMTX_OK &&
            !memcmp(rx,s->tx,s->size);
    r5_panel_report(s->seq,s->first,s->fragmented,s->size,ok,
                    (unsigned)out->result,out->entries,ok?rx:NULL);
    g_clear_pointer(&s->tx,g_free);
}
