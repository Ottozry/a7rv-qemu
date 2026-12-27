/* SPDX-License-Identifier: GPL-2.0-only
 * ILCE-7RM5 4.00 IDT, first OPD grid only. Register offsets are bytes.
 * Profile derived from CP driver, local IDT program table and run 157.
 * Approximation: evenly partition the active sensor; expand linear12 to
 * 17 bits. This is not calibrated against a physical camera. No firmware
 * state or business addresses are inputs. No AE decision or IRQ injection.
 */
#ifndef R5_V9C_IRQ_IDT_GRID_H
#define R5_V9C_IRQ_IDT_GRID_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum {
    IDT_GRID_X_C = 11, IDT_GRID_Y_C = 9, IDT_GRID_STRIDE_C = 12,
    IDT_GRID_BYTES_C = IDT_GRID_X_C * IDT_GRID_Y_C * IDT_GRID_STRIDE_C,
    IDT_GRID_STATUS_C = 0x10b8 / 4, IDT_GRID_MIN_WORDS_C = 0x17e0 / 4
};
typedef bool (*IdtGridReadC)(void *, uint32_t, uint8_t *, size_t);
typedef bool (*IdtGridWriteC)(void *, uint32_t, const uint8_t *, size_t);
typedef uint16_t (*IdtGridLightC)(unsigned, unsigned, unsigned, unsigned, unsigned);

typedef struct {
    uint32_t program, dma, width, height;
    uint8_t desc[0x2a]; /* channel 12 header and both sets of edges */
    unsigned frame;
    bool loaded, active, selected, pending;
} IdtGridC;

static inline uint32_t idt_grid_le_c(const uint8_t *p)
{
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 |
           (uint32_t)p[3] << 24;
}

static inline void idt_grid_store_c(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/* CP 26e3be/26e3cc, 7766ce/7766d4. Use the image supplied by the guest at
 * +30, not a host file. Structural checks identify this ABI, not a full
 * instruction emulator. Local 0x500xx matches scratch +0x10xx. */
static inline bool idt_grid_program_c(uint32_t base, IdtGridReadC rd, void *ctx)
{
    uint8_t h[32], p[0x54];
    if (!rd || !base || (base & 3) || base > 0x80000000u - 0x40000u ||
        !rd(ctx, base, h, sizeof(h)) ||
        idt_grid_le_c(h) != 0xb03b003du ||
        idt_grid_le_c(h + 8) != 0x40100006u) return false;
    uint32_t n = idt_grid_le_c(h + 0x18), index = idt_grid_le_c(h + 0x1c);
    if (n > 0x40000 || n < 0x34 || index > n - 0x34 || (index & 3) ||
        !rd(ctx, base + index + 12 * 4, h, 4)) return false;
    uint32_t off = idt_grid_le_c(h);
    if (off < 0x20 || (off & 3) || off > index || index - off < 0xd88 ||
        !rd(ctx, base + off, h, sizeof(h)) ||
        idt_grid_le_c(h) != 0xb01f003du ||
        idt_grid_le_c(h + 8) != 0x40100c06u ||
        idt_grid_le_c(h + 0x10) != 0xd0 ||
        idt_grid_le_c(h + 0x14) != 0x1870 || 0x1870 > index - off ||
        !rd(ctx, base + off + 0x5f4, p, sizeof(p))) return false;
    return idt_grid_le_c(p) == 0x50098 &&
           idt_grid_le_c(p + 0x2c) == 0x5009c &&
           idt_grid_le_c(p + 0x50) == 0x500b8 &&
           rd(ctx, base + off + 0xd84, h, 4) && idt_grid_le_c(h) == 0x500b8;
}

/* PIG phase 3, before the two CAM_HS commands. Use the active bounds
 * (754196, 7541b4), independent of the separate YDET histogram window.
 * Horizontal/vertical cell placement and light response are provisional. */
static inline bool idt_grid_begin_c(IdtGridC *s, unsigned frame,
                                    const uint32_t *l2, size_t words)
{
    if (!s) return false;
    s->active = s->selected = s->pending = false;
    s->dma = 0;
    if (!s->loaded || !l2 || words < 0xd4 / 4) return false;
    uint32_t a = l2[0x18 / 4], b = l2[0x1c / 4], wh = l2[0xd0 / 4];
    uint32_t w = wh & 65535u, h = wh >> 16;
    if ((a & 65535u) + w != (b & 65535u) + 1 ||
        (a >> 16) + h != (b >> 16) + 1 || w < 11 || h < 9 ||
        w % 4 || h % 4 || l2[0xcc / 4] != wh / 4 ||
        ((w + 10) / 11) * ((h + 8) / 9) > 32768u) return false;
    s->width = w;
    s->height = h;
    s->frame = frame;
    s->active = true;
    return true;
}

static inline bool idt_grid_enabled_c(const uint32_t *r)
{
    return r[0] == 1 && r[1] == 1 && r[0x60 / 4] == 0 &&
           r[0x110 / 4] == 0x40000;
}

/* CAM_HS 775e90 table d3066c supplies word addresses, +17dc is in
 * bytes. Restrict to the observed pair layout in CP DDR. Never use the
 * CPU-side mt_ec_in pointers or infer a destination when +109c is absent. */
static inline uint32_t idt_grid_dma_c(const uint32_t *r)
{
    uint32_t slot = r[0x109c / 4], pool = r[0x17dc / 4];
    if (pool < 0x30000000u || pool > 0x40000000u - 0x14000u ||
        (pool & 0xffu) || slot > 0x1fffffffu) return 0;
    uint32_t dma = slot * 4u;
    if ((dma != pool + 0x6000 && dma != pool + 0x10000) ||
        r[0x108c / 4] != slot - 0x100 || r[0x10b0 / 4] != slot - 0x80 ||
        r[0x1098 / 4] != slot - 0x40 || r[0x10a4 / 4] != slot + 0xe80 ||
        r[0x10bc / 4] != slot + 0xf00) return 0;
    return dma;
}

/* Run 159: scratch +1098 points to a separate descriptor, +4 is
 * a word address in the same pool. Only the observed 11x9 pattern is
 * supported. The two index vectors are not absolute sensor coordinates.
 * Treat their intervals as normalized widths in this optical estimate. */
static inline bool idt_grid_desc_c(IdtGridC *s, IdtGridReadC rd, void *ctx)
{
    uint8_t *p = s->desc;
    if (!rd || !rd(ctx, s->dma - 0x100u, p, sizeof(s->desc)) ||
        idt_grid_le_c(p) != 1 ||
        idt_grid_le_c(p + 4) != (s->dma - 0x6000u) / 4u ||
        idt_grid_le_c(p + 8) || idt_grid_le_c(p + 12) != 0x4390 ||
        idt_grid_le_c(p + 16) != 0x2d08) return false;
    for (unsigned i = 0; i <= IDT_GRID_X_C; ++i)
        if (p[0x14 + i] != i) return false;
    for (unsigned j = 0; j <= IDT_GRID_Y_C; ++j)
        if (p[0x20 + j] != j) return false;
    return true;
}

/* Called only for +0xc doorbells. A new command invalidates any pending
 * work; the accepted pair is 2 then 4 within one PIG frame. CP 776e3a
 * writes +310=1 immediately before 776d24 and 776d30. */
static inline bool idt_grid_request_c(IdtGridC *s, uint32_t *r, size_t words,
                                      uint32_t cmd, IdtGridReadC rd, void *ctx)
{
    if (!s) return false;
    bool pair = s->selected;
    s->selected = s->pending = false;
    if (!r || words < IDT_GRID_MIN_WORDS_C) {
        s->loaded = false;
        return false;
    }
    r[IDT_GRID_STATUS_C] &= 0xffff0000u;
    if (cmd == 1) {
        memset(s, 0, sizeof(*s));
        s->program = r[0x30 / 4];
        s->loaded = idt_grid_enabled_c(r) &&
                    idt_grid_program_c(s->program, rd, ctx);
        return s->loaded;
    }
    if (!s->loaded || !s->active || !idt_grid_enabled_c(r) ||
        r[0x30 / 4] != s->program || r[0x310 / 4] != 1) return false;
    uint32_t dma = idt_grid_dma_c(r);
    if (!dma) return false;
    if (cmd == 2) {
        s->dma = dma;
        s->selected = true;
    } else if (cmd == 4 && pair && s->dma == dma) {
        if (!idt_grid_desc_c(s, rd, ctx)) return false;
        s->pending = true;
    } else return false;
    return true;
}

/* Provisional physical profile, no normalization or exposure policy.
 * Reads 32b87a/7e, 32b896 and 32b8a8 consume u16 n, u32 sum and
 * (sum/n)>>1. Quantize the 12-bit irradiance to a 17-bit linear code.
 * 32b8a0..32b8be shifts +8 once, 32b9e6..32ba4e clips to u16, and
 * 32b93e/86d400 carry this separate luminance into the 9x7 crop. Model
 * +8 as mean radiance in the monochrome profile. Actual color weighting
 * is unverified. Preserve +2 and other outputs from +0x4a4 onward. */
static inline bool idt_grid_linear17_c(const IdtGridC *s, IdtGridLightC light,
                                       uint8_t *p)
{
    const uint8_t *xedge = s->desc + 0x14, *yedge = s->desc + 0x20;
    for (unsigned j = 0; j < IDT_GRID_Y_C; ++j) {
        unsigned top = yedge[j] * s->height / yedge[IDT_GRID_Y_C];
        unsigned end = yedge[j + 1] * s->height / yedge[IDT_GRID_Y_C];
        for (unsigned i = 0; i < IDT_GRID_X_C; ++i, p += IDT_GRID_STRIDE_C) {
            unsigned left = xedge[i] * s->width / xedge[IDT_GRID_X_C];
            unsigned right = xedge[i + 1] * s->width / xedge[IDT_GRID_X_C];
            unsigned n = (right - left) * (end - top);
            uint32_t sum = 0;
            for (unsigned y = top; y < end; ++y) {
                for (unsigned x = left; x < right; ++x) {
                    uint32_t raw = light(x, y, s->frame, s->width, s->height);
                    if (raw > 4095) return false;
                    sum += raw << 5;
                }
            }
            p[0] = (uint8_t)n;
            p[1] = (uint8_t)(n >> 8);
            idt_grid_store_c(p + 4, sum);
            idt_grid_store_c(p + 8, sum / n);
        }
    }
    return true;
}

/* Only on successful PIG phase 6, before its existing IRQ. Bind the result
 * to the latched frame/slot; reject cancellation, reconfiguration, partial
 * data and repeats. CAM_VD_POST 2e83d8 and 2e8460 test the low halfword.
 * No independent completion IRQ is inferred from this status test. */
static inline bool idt_grid_finish_c(IdtGridC *s, uint32_t *r, size_t words,
                                     unsigned frame, IdtGridLightC light,
                                     IdtGridReadC rd, IdtGridWriteC wr, void *ctx)
{
    if (!s) return false;
    bool pending = s->pending;
    s->active = s->selected = s->pending = false;
    if (!pending || !r || words < IDT_GRID_MIN_WORDS_C || !light || !rd ||
        !wr || !s->loaded || s->frame != frame || !s->dma ||
        !idt_grid_enabled_c(r) || s->program != r[0x30 / 4] ||
        s->dma != idt_grid_dma_c(r)) return false;
    uint8_t p[IDT_GRID_BYTES_C], desc[sizeof(s->desc)];
    if (!rd(ctx, s->dma - 0x100u, desc, sizeof(desc)) ||
        memcmp(desc, s->desc, sizeof(desc)) ||
        !rd(ctx, s->dma, p, sizeof(p)) ||
        !idt_grid_linear17_c(s, light, p) ||
        !wr(ctx, s->dma, p, sizeof(p))) return false;
    r[IDT_GRID_STATUS_C] = (r[IDT_GRID_STATUS_C] & 0xffff0000u) | 0x1000u;
    return true;
}
#endif /* R5_V9C_IRQ_IDT_GRID_H */
