/* SPDX-License-Identifier: GPL-2.0-only
 * FG input on channel 0. The camera programs a split preload at
 * 0xf48081d0/d4 and samples a split snapshot at 0xf48081e8/ec.
 * No access to guest memory, input codes, exposure parameters or timers.
 * Single CP board, same serialized device callbacks as cp-pad.inc.
 */
#ifndef R5_FG9_INCLUDED
#define R5_FG9_INCLUDED
static struct {
    uint32_t offset;
    unsigned edge, sampled;
} fg9;

static bool fg9_edge(int key, int64_t now)
{
    if (key != '[' && key != ']') return false;
    int dir = key == ']' ? 1 : -1;
    fg9.offset += (uint32_t)dir;
    fprintf(stderr, "R5CP9 FG edge=%u delta=%d offset=%08x host_us=%"PRId64" time=%"PRId64"\n",
            ++fg9.edge, dir, fg9.offset, (int64_t)g_get_monotonic_time(), now);
    return true;
}

/* Reprogramming the initial count starts a new count interval. */
static void fg9_preload(void)
{
    fg9.offset = 0;
    fg9.sampled = fg9.edge;
}

/* Called once per accepted snapshot, after copying the preload halves.
 * Never consume an edge on a guest read, busy poll or rejected strobe.
 * The active mode is bit 0, configured by the 4.00 CP at 0xa35a0e.
 */
static void fg9_snapshot(uint32_t *ports, unsigned latch, int64_t now)
{
    if (!(ports[0x81cc/4] & 1)) return;
    uint32_t count = (ports[0x81d0/4] & 0xffffu) | (ports[0x81d4/4] << 16);
    count += fg9.offset;
    ports[0x81e8/4] = count & 0xffffu;
    ports[0x81ec/4] = count >> 16;
    if (fg9.edge == fg9.sampled) return;
    fg9.sampled = fg9.edge;
    fprintf(stderr, "R5CP9 FG sampled=%u latch=%u count=%08x host_us=%"PRId64" time=%"PRId64"\n",
            fg9.sampled, latch, count, (int64_t)g_get_monotonic_time(), now);
}
#endif
