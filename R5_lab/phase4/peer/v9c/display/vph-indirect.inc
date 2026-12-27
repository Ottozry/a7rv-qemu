/* SPDX-License-Identifier: GPL-2.0-only
 * Optional append to vph_mask_c[] after vph-mask.inc, before its closing }.
 * 4.00 table 11195e4, indices 22..29; b39be2..b39cd4, b837f2/f6.
 * 4.00 table e60c74, indices 110..117; b63456/68/7a -> b6348a.
 * Read-only entries are idle/reset storage only. No hardware completions.
 */
#define VPH_WINDOW_C(base) \
    [((base)+0x000)/4] = 0xffffffffu, \
    [((base)+0x004)/4] = VPH_RO_C, \
    [((base)+0x008)/4] = 0xffffffffu, \
    [((base)+0x00c)/4] = VPH_RO_C, \
    [((base)+0x010)/4] = 1u, \
    [((base)+0x01c)/4] = 1u, \
    [((base)+0x020)/4] = 1u, \
    [((base)+0x024)/4] = 0xffu, \
    [((base)+0x028)/4] = 0xffffu, \
    [((base)+0x02c)/4] = 0xffffu, \
    [((base)+0x030)/4] = 0x3fu, \
    [((base)+0x034)/4] = 0x3fu, \
    [((base)+0x054)/4] = 0xffu, \
    [((base)+0x058)/4] = 0xffu, \
    [((base)+0x05c)/4] = 0xffffffffu, \
    [((base)+0x100)/4] = 0xffffffffu, \
    [((base)+0x104)/4] = 0xffffffffu, \
    [((base)+0x108)/4] = 0xffffffffu,
VPH_WINDOW_C(0x2000)
VPH_WINDOW_C(0x8000)
VPH_WINDOW_C(0x3000)
VPH_WINDOW_C(0x9000)
VPH_WINDOW_C(0xc000)
VPH_WINDOW_C(0xd000)
VPH_WINDOW_C(0xa000)
VPH_WINDOW_C(0xb000)
#undef VPH_WINDOW_C
    [0x5218/4] = VPH_RO_C, /* b84282..b8428c */
