/* MPR <-> media bus address translation. No access to the referenced memory. */
#ifndef R5_AXIS_H
#define R5_AXIS_H
#include <stdint.h>
#include <string.h>
static const struct axis_entry { uint64_t physical,bus,length; } ranges[]={
#include "regions.h"
};
struct media_request{
    uint32_t opcode;
    uint16_t count,reverse;
    uint64_t reply,slots[8];
};
struct media_answer{
    uint32_t opcode;
    uint16_t pad;
    uint8_t failed,reason;
    uint64_t count,slots[8];
};
_Static_assert(sizeof(struct media_request)==80 && sizeof(struct media_answer)==80,"media ABI");
static int address_service(const struct media_request *q,struct media_answer *a){
    memset(a,0,sizeof *a);
    if(q->opcode!=0xb850u || (q->reply&~UINT64_C(0xfff))!=0x803c6000u)return -1;
    a->opcode=q->opcode;
    if(q->count>8||q->reverse>1){
        a->failed=1;a->reason=0x11;return 1;
    }
    for(unsigned i=0;i<q->count;i++){
        const uint64_t v=q->slots[i];
        unsigned matched=0;
        for(unsigned j=0;j<sizeof(ranges)/sizeof(ranges[0]);j++){
            const struct axis_entry *row=ranges+j;
            uint64_t from=q->reverse?row->bus:row->physical;
            uint64_t to=q->reverse?row->physical:row->bus;
            if(v>=from&&v-from<row->length){
                matched++;
                a->slots[i]=to+(v-from);
            }
        }
        if(matched!=1){a->failed=1;a->reason=6;return 1;}
    }
    a->count=q->count;
    return 1;
}
#endif
