/* SPDX-License-Identifier: GPL-2.0-only
 * Stage 2/3 image parameters in 4.00, bounded by the driver bodies in
 * pair/offline/param_index.py. Only 32-bit words selected by the CP.
 * No AA commands, results, dither windows or frame completion here.
 */
static bool pipe_param_b(unsigned bank,unsigned off)
{
    unsigned stage;
    switch(bank){
    case 0xf382:case 0xf392:case 0xf3c2:stage=2;break;
    case 0xf383:case 0xf393:case 0xf3c3:stage=3;break;
    default:return false;
    }
    unsigned bit=(off&255)/4;
    switch((stage<<16)|(off&0xff00)){
    case 0x27000: return (UINT64_C(0x00000007ffa07ffe) >> bit)&1; /* 7547e2 */
    case 0x28300: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 754b18 */
    case 0x28400: return (UINT64_C(0x000000001bfbfffe) >> bit)&1; /* 754e1c */
    case 0x2c000: return (UINT64_C(0x000007f7773ff010) >> bit)&1; /* 755496 */
    case 0x2d800: return (UINT64_C(0xfffffffc07f01800) >> bit)&1; /* 763fa2 */
    case 0x2d900: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 764174 */
    case 0x2da00: return (UINT64_C(0x0000000003ffffff) >> bit)&1; /* 76447c */
    case 0x2dc00: return (UINT64_C(0x0000000000000001) >> bit)&1; /* 764cc2 */
    case 0x37000: return (UINT64_C(0x000000fffb7fff0f) >> bit)&1; /* 76244a */
    case 0x37100: return (UINT64_C(0x000000000000001f) >> bit)&1; /* 763d6e */
    case 0x37200: return (UINT64_C(0x000000000003fcff) >> bit)&1; /* 763de2 */
    case 0x37300: return (UINT64_C(0x000000000000000f) >> bit)&1; /* 763e04 */
    case 0x37400: return (UINT64_C(0x000000fcffffffff) >> bit)&1; /* 7625a8 */
    case 0x37800: return (UINT64_C(0x000000ffffffffdf) >> bit)&1; /* 762486 */
    case 0x38800: return (UINT64_C(0x00000000000000ff) >> bit)&1; /* 765678 */
    case 0x38900: return (UINT64_C(0x07fff7ffffffffff) >> bit)&1; /* 764cee */
    case 0x39000: return (UINT64_C(0x83cffff7e7200000) >> bit)&1; /* 761f12 */
    case 0x3a000: return (UINT64_C(0x0078003ffdffffff) >> bit)&1; /* 75722c */
    case 0x3a100: return (UINT64_C(0x000000000000007f) >> bit)&1; /* 755a54 */
    case 0x3a200: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 755c0a */
    case 0x3a300: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 755c16 */
    case 0x3a400: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 755c46 */
    case 0x3a500: return (UINT64_C(0x001fffffffffffff) >> bit)&1; /* 7560aa */
    case 0x3a800: return (UINT64_C(0x00000000003cd7f5) >> bit)&1; /* 758ba8 */
    case 0x3a900: return (UINT64_C(0x00000000003ffffe) >> bit)&1; /* 75584e */
    case 0x3aa00: return (UINT64_C(0x1fff1000001f7fff) >> bit)&1; /* 7579ae */
    case 0x3ab00: return (UINT64_C(0x1c00000000000001) >> bit)&1; /* 757da0 */
    case 0x3ac00: return (UINT64_C(0x00fbfb1ffffffff3) >> bit)&1; /* 757ebe */
    case 0x3ad00: return (UINT64_C(0x000000000007fffb) >> bit)&1; /* 756fdc */
    case 0x3ae00: return (UINT64_C(0x001f9000007f807f) >> bit)&1; /* 758a5a */
    case 0x3ba00: return (UINT64_C(0x001ffff7775fffff) >> bit)&1; /* 758422 */
    case 0x3bb00: return (UINT64_C(0x79fc79fc3ffff1ff) >> bit)&1; /* 755ae2 */
    case 0x3bc00: return (UINT64_C(0x00000000000f8007) >> bit)&1; /* 755b88 */
    default:return false;
    }
}
