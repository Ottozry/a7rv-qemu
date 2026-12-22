/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define RETAIN_LIMIT 2u
#include "transport.c"
#include "test_exports.c"

static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER, gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t condition = PTHREAD_COND_INITIALIZER;
static unsigned int frees, fail_free, block_free, free_entered, allow_free;
static int registration_rc;
unsigned long _raw_spin_lock_irqsave(u32 *lock) {
    assert(lock == &lock_word);assert(!pthread_mutex_lock(&mutex));++fake_depth;return 7;
}
void _raw_spin_unlock_irqrestore(u32 *lock, unsigned long flags) {
    assert(lock == &lock_word && flags == 7);--fake_depth;assert(!pthread_mutex_unlock(&mutex));
}
u32 osal_get_msg_src(void *message) { return ((u32 *)message)[-3]; }
int osal_reg_public(long slot) {
    assert(((int (**)(u32, void *))slot)[0] == receive);
    assert(((int (**)(u32, void *))slot)[1] == reject_sync);
    return registration_rc;
}
#include <stdarg.h>
static unsigned reported,uncertain;
int printk(const char *format, ...) {
    if (strstr(format,"R5_CP_CALLER ")) {
        char buf[128];va_list args;
        va_start(args,format);vsnprintf(buf,sizeof(buf),format,args);va_end(args);
        assert(strstr(buf,"dst=0x912503d0 seq=2 tid=123 comm=Fixture Thread\n"));
        ++reported;
    }
    if (strstr(format,"R5_CP_CALLER_UNCERTAIN")) ++uncertain;
    return 0;
}
int osal_free_msg(u32 id, void *message) {
    assert(id == ((u32 *)message)[-4]);
    __atomic_add_fetch(&frees, 1, __ATOMIC_RELAXED);
    assert(!pthread_mutex_lock(&gate));
    if (block_free) {
        ++free_entered;assert(!pthread_cond_broadcast(&condition));
        while (!allow_free) assert(!pthread_cond_wait(&condition, &gate));
    }
    assert(!pthread_mutex_unlock(&gate));
    if (fail_free) return -5;
    free((u8 *)message - 16);return 0;
}
static void *message(u32 size, u32 id, u32 source, u32 opcode) {
    u32 *raw = calloc(1, 16 + size);assert(raw);
    raw[0] = id;raw[1] = source;raw[2] = size;
    if (size >= 4) raw[4] = opcode;
    return raw + 4;
}
static void *notice(void) {
    u32 *p = message(96, 0x92a208fcU, 0xa5a5a5a5U, 0);p[1] = 3;
    p[2] = 0xffffffffU;p[3] = 0xffffffffU;return p;
}
static void *worker(void *unused) {
    (void)unused;
    for (unsigned int i = 0; i < 1000; ++i) assert(!receive(0x92a208fcU, notice()));
    return NULL;
}
static void *failed_worker(void *unused) {
    (void)unused;assert(!receive(0x92a208fcU, notice()));return NULL;
}
int main(void) {
    assert(!init_module());assert(ready == 172);registration_rc = -1018;assert(init_module() == -1018);assert(ready == 172);
    assert(reject_sync(0x90000123U, NULL) == -1024);
    void *sync = message(4, 0x90000123U, 0, 0x11223344U);
    assert(reject_sync(0x90000123U, sync) == -1020 && !frees && !accepted);
    assert(*(u32 *)sync == 0x11223344U);free((u8 *)sync - 16);
    assert(receive(0x92a208fcU, NULL) == -1024);
    void *bad = message(4097, 0x92a208fcU, 0, 0);
    assert(receive(0x92a208fcU, bad) == -1024);free((u8 *)bad - 16);
    bad = message(4, 0x82a208fcU, 0, 0);
    assert(receive(0x82a208fcU, bad) == -1020);free((u8 *)bad - 16);
    assert(!receive(0x92a208fcU, notice()));
    assert(frees == 1 && accepted == 1 && released == 1);
    assert(history[0].padding[8] == 0 && history[0].padding[11] == 0);
    const u32 ids[] = {WATCH_DEST, WATCH_DEST, 0x90030001U, 0x92840747U};
    const u32 sizes[] = {1504, 44, 12, 4096};
    for (unsigned int i = 0; i < 4; ++i)
        assert(!receive(ids[i], message(sizes[i], ids[i], 0x80920021U, 0xdeadbeefU)));
    assert(!receive(0x90000123U, message(0, 0x90000123U, 0, 0)));
    assert(frees == 6 && released == 6 && !retained_count && !inflight_count);
    assert(history[5].bytes == 0 && history[5].padding[0] == 0);
    assert(caller_seen==1 && reported==1 && !uncertain);
    r5_report_context(99,0);
    r5_report_context(99,2);
    fake_depth=1;
    r5_report_context(99,1);
    fake_depth=0;
    assert(uncertain==3 && reported==1);
    puts("CP_CALLER_PASS target_only=1 once=1 inconclusive=3");
    pthread_t threads[2];
    for (unsigned int i = 0; i < 2; ++i) assert(!pthread_create(&threads[i], NULL, worker, NULL));
    for (unsigned int i = 0; i < 2; ++i) assert(!pthread_join(threads[i], NULL));
    assert(frees == 2006 && accepted == 2006 && released == accepted);
    for (unsigned int i = 0; i < 2; ++i) assert(!retained[i].message);
    fail_free = block_free = 1;
    for (unsigned int i = 0; i < 2; ++i) assert(!pthread_create(&threads[i], NULL, failed_worker, NULL));
    assert(!pthread_mutex_lock(&gate));
    while (free_entered != 2) assert(!pthread_cond_wait(&condition, &gate));
    assert(inflight_count == RETAIN_LIMIT && !retained_count);
    bad = message(4, 0x90000123U, 0, 0x55);
    assert(receive(0x90000123U, bad) == -1020);free((u8 *)bad - 16);
    allow_free = 1;assert(!pthread_cond_broadcast(&condition));assert(!pthread_mutex_unlock(&gate));
    for (unsigned int i = 0; i < 2; ++i) assert(!pthread_join(threads[i], NULL));
    assert(rejected==1);assert(faulted && retained_count == 2 && !inflight_count && accepted == released + retained_count);
    for (unsigned int i = 0; i < 2; ++i) {
        assert(retained[i].message && retained[i].release_error == -5);
        free((u8 *)retained[i].message - 16); /* Fixture teardown after all actors exited. */
    }
    bad = notice();unsigned int before = frees;
    assert(receive(0x92a208fcU, bad) == -1020);free((u8 *)bad - 16);assert(frees == before);
assert(groups==6 && !ungrouped && recorded==accepted && accepted==2008);
    assert(bins[0].hits==2003 && bytes1504==1 && !observed1504);
    unsigned long flags = _raw_spin_lock_irqsave(&lock_word);
    const u32 s=0xa1e053, d=0x92b4086f, c=0x2300, b=1504;
    assert(record_group(s,d,c,b).hits==1);
    assert(record_group(s,d,c,b).hits==2);
    assert(record_group(s+1,d,c,b).hits==1);
    assert(record_group(s,d+1,c,b).hits==1);
    assert(record_group(s,d,c+1,b).hits==1);
    assert(record_group(s,d,c,b+1).hits==1);
    assert(groups==11 && observed1504==2 && bytes1504==6);
    for (u32 i=11; i<GROUP_LIMIT; ++i) assert(record_group(s,d,i,b+2).bin==i);
    assert(record_group(0,0,1,b).hits==0 && ungrouped==1);
    assert(record_group(s,d,c,b).hits==3 && observed1504==3 && bytes1504==8);
    u64 total = ungrouped;
    for (u32 i=0; i<GROUP_LIMIT; ++i) total+=bins[i].hits;
    assert(total==recorded && groups==GROUP_LIMIT);
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    assert(channel1504==4);
    puts("CP_GROUP_PASS dimensions=4 capacity=32 overflow=1 concurrent=1 nodes=172");

    puts("CP_TRANSPORT_OWNERSHIP_PASS threads=2 released=2006 failures_retained=2 reserved_failure_slot=1 unknown_skipped=1");
}
