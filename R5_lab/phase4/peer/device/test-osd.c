/* Synthetic messages. No device or guest I/O. */
#include <assert.h>
#include <stdio.h>
#include "osd.h"
int main(void) {
    uint32_t ctl[3]={0x1002,0,0x1003};
    uint32_t req[9]={0x1003,0,0x402,1,0,0x01e00280,0,0x01e00280,0};
    assert(!osd_route(0,ctl,12)&&!osd_route(OSD_CLIENT,ctl,11));
    assert(osd_route(OSD_CLIENT,ctl,12)==OSD_SWAP);
    assert(osd_complete(OSD_SWAP,ctl[2],OSD_CLIENT,req,36)==0x6003);
    assert(!osd_complete(OSD_SWAP,ctl[2],0,req,36));
    assert(!osd_complete(OSD_SWAP,ctl[2],OSD_CLIENT,req,32));
    assert(!osd_complete(OSD_REUSE,ctl[2],OSD_CLIENT,req,36));
    req[6]=1;
    assert(!osd_complete(OSD_SWAP,ctl[2],OSD_CLIENT,req,36));
    req[7]=0x01e0027f;
    assert(osd_complete(OSD_SWAP,ctl[2],OSD_CLIENT,req,36)==0x6003);
    req[7]=0xffff0001;
    assert(!osd_complete(OSD_SWAP,ctl[2],OSD_CLIENT,req,36));
    ctl[2]=0x1005;req[0]=0x1005;
    assert(osd_route(OSD_CLIENT,ctl,12)==OSD_REUSE);
    assert(osd_complete(OSD_REUSE,ctl[2],OSD_CLIENT,req,8)==0x6005);
    assert(!osd_complete(OSD_REUSE,ctl[2],OSD_CLIENT,req,12));
    assert(!osd_complete(OSD_REUSE,0x1003,OSD_CLIENT,req,8));
    puts("PASS OSD route, source, command matching, geometry and size");
    return 0;
}
