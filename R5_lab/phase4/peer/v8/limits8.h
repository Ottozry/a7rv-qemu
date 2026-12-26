/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef R5_SDF_LIMITS8_H
#define R5_SDF_LIMITS8_H
/* Two PCI-domain compressed input leases, separate from the endpoint BAR,
 * AP DDR, YC surfaces and memory mapped into the guest. See v8/power.py. */
#define JPEG_BUS8 0xe2000000u
#define JPEG_BANK8 0x04e00000u
#define JPEG_CAP8 0x02000000u
#define SDF_STRIDE8 (JPEG_CAP8+0x100000u)
#define CARD_PORT8 (0x800000u+2u*SDF_STRIDE8)
#endif
