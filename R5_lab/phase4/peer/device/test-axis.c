#include <assert.h>
#include <stdio.h>
#include "axis.h"
int main(void){
    struct media_request q={.opcode=0xb850,.count=1,.reply=0x803c61c4};
    struct media_answer r;
    for(unsigned i=0;i<3;i++)for(unsigned j=0;j<2;j++){
        const struct axis_entry *e=ranges+i;
        uint64_t n=j?e->length-1:0;
        q.reverse=0;q.slots[0]=e->physical+n;
        assert(address_service(&q,&r)==1&&!r.failed&&r.slots[0]==e->bus+n);
        q.reverse=1;q.slots[0]=r.slots[0];
        assert(address_service(&q,&r)==1&&!r.failed&&r.slots[0]==e->physical+n);
    }
    q.reverse=0;q.slots[0]=0x600000000ULL;
    assert(address_service(&q,&r)==1&&r.failed&&r.reason==6);
    q.count=9;
    assert(address_service(&q,&r)==1&&r.failed&&r.reason==17);
    q.count=1;q.reverse=2;
    assert(address_service(&q,&r)==1&&r.failed&&r.reason==17);
    q.reverse=0;q.reply=0x91300000;
    assert(address_service(&q,&r)<0);
    puts("R5_BUS_TEST ranges=3 boundaries=12 invalid=4");
}
