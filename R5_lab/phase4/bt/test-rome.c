#define VHCI_CORE_TEST
#include "virtual-hci.c"
#include "rome-observer.h"
#include <assert.h>
#include <stdio.h>
static unsigned seen,emitted;
static void observe(void *ctx,const struct vhci *s,uint16_t op,const uint8_t *p,size_t n,
                    const uint8_t *event,size_t len) {
    (void)ctx; (void)s; (void)event; (void)len;
    seen+=is_rome_version(op,p,n);
}
static int verify(void *ctx,const uint8_t *out,size_t len) {
    (void)ctx;
    const uint8_t unsupported[]={4,0x0e,4,1,0,0xfc,1};
    assert(len==sizeof unsupported && !memcmp(out,unsupported,len));
    ++emitted;
    return 0;
}
int main(void) {
    struct vhci state={0};
    vhci_init(&state);
    const struct vhci_io io={NULL,verify,NULL,observe};
    const uint8_t req[]={1,0,0xfc,1,0x19};
    assert(!is_rome_version(0xfc00,NULL,0));
    assert(!is_rome_version(0xfc00,req+4,2));
    assert(!is_rome_version(0xfc00,req+3,1));
    assert(!is_rome_version(0x1001,req+4,1));
    for (size_t k=0;k<sizeof req;k++) assert(vhci_feed(&state,&io,req+k,1)==0);
    assert(seen==1 && emitted==1 && !state.used);
    puts("PASS: exact Rome version input, fragmented H4, unsupported response preserved");
    return 0;
}
