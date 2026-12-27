/* SPDX-License-Identifier: GPL-2.0-only
 * CP 4.00 single-bank YDET (0xf3c3a000), static driver + run 154.
 * No firmware state, task, interrupt injection, normalization or AE.
 * The raw-to-bin transfer function must be chosen explicitly by the caller.
 */
#ifndef R5_V9C_IRQ_YDET_H
#define R5_V9C_IRQ_YDET_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef struct {
    uint32_t width, height;        /* active sensor rectangle */
    uint32_t x, y, cols, rows;     /* window relative to that rectangle */
    uint32_t step, samples;
} YdetC;

typedef struct {
    /* Digital sample v is counted at i iff edge[i] <= v < edge[i+1].
     * Repeated boundaries encode empty bins. */
    uint16_t edge[41];
} YdetEdgesC;

/* Device hypothesis only. Active histogram has 32 entries in 86955a,
 * 322540..632 moves a bin by 64 units, CP 888080..94 scales 3 steps to
 * 256. Assume quarter stops, no pedestal, saturation at 2^12 and clamp
 * the shadows to bin 0. No claim about the physical code thresholds,
 * sensor gain or highlight headroom. edge[i]=ceil(4096*2^((i-32)/4))
 * for i=1..32. Spare words read zero in this test profile only. */
static const YdetEdgesC ydet_log32_hypothesis_c = {{
    0, 20, 23, 27, 32, 39, 46, 54, 64, 77, 91, 108, 128, 153, 182, 216,
    256, 305, 363, 431, 512, 609, 725, 862, 1024, 1218, 1449, 1723,
    2048, 2436, 2897, 3445, 4096, 4096, 4096, 4096, 4096, 4096, 4096,
    4096, 4096
}};

/* Same signature as optics.inc light_c. Return linear12 for the same
 * frame as the video path. External light changes belong in that source. */
typedef uint16_t (*YdetLightC)(unsigned x, unsigned y, unsigned frame,
                                unsigned width, unsigned height);

static inline bool ydet_geometry_c(const YdetC *s)
{
    return s && s->width && s->height && s->cols && s->rows &&
           s->width <= UINT16_MAX && s->height <= UINT16_MAX &&
           s->step && s->step <= 128 && !(s->step & (s->step - 1)) &&
           s->cols % s->step == 0 &&
           s->x < s->width && s->cols <= s->width - s->x &&
           s->y < s->height && s->rows <= s->height - s->y &&
           s->samples && s->samples <= UINT16_MAX &&
           s->samples == (s->cols / s->step) * s->rows;
}

/* Snapshot once at PIG L2 start. reg[0] == 0xf3c3a000, in 32-bit words.
 * A rejected configuration invalidates the snapshot (no stale replay).
 * 758ba0 sets control words, 758c04 sets window, 754196 and 7541b4
 * program inclusive active bounds and width/height respectively. */
static inline bool ydet_latch_c(YdetC *s, const uint32_t *reg, size_t words)
{
    if (!s) return false;
    memset(s, 0, sizeof(*s));
    if (!reg || words < 0x858 / 4) return false;
    const uint32_t *ctl = reg + 0x800 / 4;
    /* Only the MaxLogVatr tuple recorded in 154. Other selectors,
     * dual banks and YLin are not silently mapped to this case. */
    if (ctl[0] != 1 || ctl[2] || ctl[4] || ctl[5] != 1 ||
        ctl[6] || ctl[7] != 1 || ctl[8] || ctl[9] != 8 ||
        ctl[10] != 1 || ctl[12] > 7 || ctl[14] != 2 || ctl[15])
        return false;

    uint32_t xy = reg[0x18 / 4], end = reg[0x1c / 4], wh = reg[0xd0 / 4];
    uint32_t left = xy & 0xffffu, top = xy >> 16;
    uint32_t width = wh & 0xffffu, height = wh >> 16;
    if (!width || !height || left + width != (end & 0xffffu) + 1u ||
        top + height != (end >> 16) + 1u ||
        ctl[18] < left || ctl[20] < top)
        return false;

    YdetC q;
    q.width = width;
    q.height = height;
    q.x = ctl[18] - left;
    q.y = ctl[20] - top;
    q.cols = ctl[19];
    q.rows = ctl[21];
    q.step = 1u << ctl[12];  /* aa9a3a, aa9b9a, aa9bb8 and aa953e */
    if (q.cols > width || q.rows > height) return false;
    q.samples = (q.cols / q.step) * q.rows;
    if (!ydet_geometry_c(&q)) return false;
    *s = q;
    return true;
}

/* At L2 end, before existing IRQ. Commit 40 raw words to the RO window
 * only after a whole valid measurement. CP owns scaling, normalization,
 * validity flags and all exposure decisions. Horizontal phase at the
 * window's first sample is a hardware assumption (not calibrated).
 */
static inline bool ydet_count12_c(const YdetC *s, unsigned frame,
                                   YdetLightC light, const YdetEdgesC *bins,
                                   uint32_t *out, size_t words)
{
    if (!ydet_geometry_c(s) || !light || !bins || !out || words < 40 ||
        bins->edge[0] || bins->edge[40] != 4096)
        return false;
    for (unsigned i = 0; i < 40; ++i)
        if (bins->edge[i] > bins->edge[i + 1]) return false;
    uint32_t counts[40] = {0};
    for (unsigned y = s->y; y < s->y + s->rows; ++y) {
        for (unsigned x = s->x; x < s->x + s->cols; x += s->step) {
            unsigned v = light(x, y, frame, s->width, s->height);
            if (v >= 4096) return false;
            unsigned lo = 0, hi = 40;
            while (hi - lo > 1) {
                unsigned mid = (lo + hi) / 2;
                if (v < bins->edge[mid]) hi = mid;
                else lo = mid;
            }
            ++counts[lo];
        }
    }
    memcpy(out, counts, sizeof(counts));
    return true;
}
#endif /* R5_V9C_IRQ_YDET_H */
