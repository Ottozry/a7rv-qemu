/* Native host test. The fake sender records exactly what the guest would send. */
#include <assert.h>
#include <stdio.h>
#include <string.h>

static unsigned trace[16][8], count;
static int fail_next;
static int r5_send_app_input(const unsigned *words)
{
    if (fail_next) {
        fail_next = 0;
        return -5;
    }
    assert(count < 16);
    memcpy(trace[count++], words, 32);
    return 0;
}
#include "touch.h"

static void check(unsigned index, unsigned phase, unsigned xy)
{
    const unsigned expected[8] = {0x270, xy, phase, 0, 0, 0, 0, 0};
    assert(index < count && memcmp(expected, trace[index], 32) == 0);
}

int main(void)
{
    assert(!r5_touch_cancel());
    assert(r5_touch(2, 0, 0) != 0);
    assert(r5_touch(3, 20, 10) != 0);
    assert(r5_touch(1, -1, 0) != 0 && r5_touch(1, 0, -1) != 0);
    assert(r5_touch(1, 640, 0) != 0 && r5_touch(1, 0, 480) != 0);
    fail_next = 1;
    assert(r5_touch(1, 24, 164) == -5 && count == 0);
    assert(!r5_touch(1, 24, 164));
    assert(r5_touch(1, 1, 1) != 0);
    assert(!r5_touch(0, 24, 164) && !r5_touch_cancel());
    check(0, 1, 0x1800a4);
    check(1, 0, 0x1800a4);

    assert(!r5_touch(1, 0, 0));
    check(2, 1, 0);
    for (int n = 1; n <= 8; n++) {
        assert(!r5_touch(2, 80*n-1, 60*n-1));
        check(2+n, 2, ((80*n-1)<<16) | (60*n-1));
    }
    fail_next = 1;
    assert(r5_touch(2, 0, 0) == -5);
    fail_next = 1;
    assert(r5_touch_cancel() == -5);
    assert(r5_touch(1, 123, 321) != 0 && count == 11);
    assert(!r5_touch_cancel() && !r5_touch_cancel() && count == 12);
    check(11, 0, 0x027f01df);
    puts("touch: tap, drag, bounds, cancellation, ownership and send failures passed");
    return 0;
}
