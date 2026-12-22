/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <string.h>
#include <unistd.h>
#include "rotary.h"
#include "contacts.h"

static unsigned sent[32][8], count, packet[8], owner, size, freed;
static int fail, no_mem;
static int alloc(unsigned q, void **out, unsigned bytes, unsigned num)
{
    assert(num == 1);
    assert((q == 0x5503e0 && bytes == 32) || (q == 0x80920021 && bytes == 16));
    if (no_mem)
        return -7;
    size = bytes;
    owner = 0;
    *out = packet;
    return 0;
}
static void source(void *msg, unsigned id)
{
    assert(msg == packet);
    owner = id;
}
static int send_packet(unsigned q, void *msg)
{
    assert(msg == packet);
    if (q == 0x80920021) {
        const unsigned expected[] = {0x920141, 7, 0x1c, 0x21};
        assert(owner == 0x807a0028 && !memcmp(msg, expected, sizeof expected));
        assert(!r5_shutter_level);
    } else {
        assert(q == 0x5503e0 && owner == q);
    }
    if (fail && !--fail)
        return -5;
    assert(count < 32);
    memcpy(sent[count++], msg, size);
    return 0;
}
static int release(unsigned q, void *msg)
{
    assert((q == 0x80920021 || q == 0x5503e0) && msg == packet);
    freed++;
    return 0;
}

static void edge(int n, unsigned code, unsigned state)
{
    unsigned expected[] = {code, 0, state, 0, 0, 0, 0, 0};
    assert(!memcmp(sent[n], expected, sizeof expected));
}

int main(void)
{
    r5_app_ops = (struct r5_input_ops){alloc, source, send_packet, release};
    assert(r5_shutter(-1) && r5_shutter(3));
    assert(!r5_shutter(0) && !count);
    assert(!r5_shutter(1) && !r5_shutter(1) && count == 1);
    assert(!r5_rotary(1, 1) && r5_shutter_level == 1);
    assert(!r5_shutter(2) && !r5_shutter(1) && !r5_shutter(0));
    edge(0, 0x1f1, 1);
    /* Dial calibration belongs to test-rotary. Here we check that one
       independent clockwise event survived between the two contacts. */
    assert((sent[1][0] >> 24) == 0x10 && (int)sent[1][2] > 0);
    edge(2, 0xa7, 1);
    edge(3, 0xa7, 0);
    edge(4, 0x1f1, 0);
    assert(count == 5);
    fail = 2;
    assert(r5_shutter(2) == -5 && r5_shutter_level == 1);
    assert(!r5_shutter(2) && r5_shutter_level == 2);
    fail = 1;
    assert(r5_off() == -5 && r5_shutter_level == 2 && count == 7);
    assert(!r5_off() && !r5_shutter_level && count == 10);
    edge(5, 0x1f1, 1);
    edge(6, 0xa7, 1);
    edge(7, 0xa7, 0);
    edge(8, 0x1f1, 0);
    assert(freed == 2 && sent[9][0] == 0x920141);
    no_mem = 1;
    assert(r5_off() == -7 && count == 10 && freed == 2);
    no_mem = 0;
    fail = 1;
    assert(r5_off() == -5 && count == 10 && freed == 3);
    puts("R5_CONTACTS_TEST PASS");
    return 0;
}
