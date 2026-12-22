/* SPDX-License-Identifier: GPL-2.0-only
 * A lease on a pinned, immutable PCI record. Only the matching owner can
 * close it. The reply queue is transient, so use the sender's task ID.
 * Call while holding the virtual transport's existing serialization lock.
 * No physical media or persistent writes are modeled here. */
#define R5_RECORD_INITIAL 0x72560000U
struct r5_reader {
    u32 owner,ticket;
};
static int r5_record_result(struct r5_reader *s,u32 task,u32 phase,u32 ticket){
    if(!task || (phase!=3 && phase!=0))return -22;
    if((ticket & 0xffff0000U)!=R5_RECORD_INITIAL)return -19;
    if(phase==3) {
        if(s->owner)return -16;
        s->owner=task;
        s->ticket=ticket;
        return 0;
    }
    if(!s->owner || s->owner!=task)return -22;
    /* One and only one subsequent channel-4 operation must have completed
       with exact length, correct direction, destinations and readback. */
    u32 expected=R5_RECORD_INITIAL | (((s->ticket>>1)+1U)&0x7fffU)<<1 | 1U;
    s->owner=0;
    s->ticket=0;
    return ticket==expected?0:-5;
}
