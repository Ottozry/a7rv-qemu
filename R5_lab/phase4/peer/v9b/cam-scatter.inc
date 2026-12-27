/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 parameter scatter. 753e2e, 753eac, 753efc, 25db24, 753f94,
 * 75401c, 754072, 7540c8, 25dbb8, 754144. Each bit represents one word in
 * a separate page, keyed by stage as well as byte offset. No DMA.
 */
static bool scatter_b(unsigned bank,unsigned off)
{
    unsigned stage;
    switch(bank){
    case 0xf341:case 0xf351:case 0xf3c1:stage=1;break;
    case 0xf382:case 0xf392:case 0xf3c2:stage=2;break;
    case 0xf383:case 0xf393:case 0xf3c3:stage=3;break;
    default:return false;
    }
    unsigned bit=(off&255)/4;
    switch((stage<<16)|(off&0xff00)){
    case 0x10400: return (UINT64_C(0x000001c7f7fffd00) >> bit)&1; /* 0xd11ea4, 0xd1202c */
    case 0x10500: return (UINT64_C(0x000000003fe087c3) >> bit)&1; /* 0xd11ea4, 0xd1202c */
    case 0x10600: return (UINT64_C(0x00000000000000c3) >> bit)&1; /* 0xd11ea4, 0xd1202c */
    case 0x10700: return (UINT64_C(0x00000000000000c3) >> bit)&1; /* 0xd11ea4, 0xd1202c */
    case 0x10800: return (UINT64_C(0x000000000000ff83) >> bit)&1; /* 0xd11ea4, 0xd1202c */
    case 0x14500: return (UINT64_C(0x0000000001fe0000) >> bit)&1; /* 0xd11ea4 */
    case 0x15300: return (UINT64_C(0x0000000000000004) >> bit)&1; /* 0xd11ea4 */
    case 0x16600: return (UINT64_C(0x000000000000000f) >> bit)&1; /* 0xd11ea4 */
    case 0x20100: return (UINT64_C(0x0010000000000000) >> bit)&1; /* 0x25db9c */
    case 0x20400: return (UINT64_C(0x0000000000007d00) >> bit)&1; /* 0xd1209c */
    case 0x20500: return (UINT64_C(0x0000000000007d00) >> bit)&1; /* 0xd1209c */
    case 0x20600: return (UINT64_C(0x0000001d001bfd00) >> bit)&1; /* 0xd1213c */
    case 0x20700: return (UINT64_C(0x000000770003fd00) >> bit)&1; /* 0xd12204 */
    case 0x20800: return (UINT64_C(0x0000000000007d00) >> bit)&1; /* 0x25db9c */
    case 0x20900: return (UINT64_C(0x00000000177ffd00) >> bit)&1; /* 0xd122bc */
    case 0x27000: return (UINT64_C(0x00000000005f0001) >> bit)&1; /* 0xd1209c */
    case 0x28400: return (UINT64_C(0x00000000017c0039) >> bit)&1; /* 0xd1213c */
    case 0x2c000: return (UINT64_C(0x0000000000000f4e) >> bit)&1; /* 0xd12204 */
    case 0x2d700: return (UINT64_C(0x0000000000000201) >> bit)&1; /* 0xd122bc */
    case 0x2d800: return (UINT64_C(0x000000000000c605) >> bit)&1; /* 0xd122bc */
    case 0x2da00: return (UINT64_C(0x0000003ffc000000) >> bit)&1; /* 0xd122bc */
    case 0x2dc00: return (UINT64_C(0x0000000000000002) >> bit)&1; /* 0xd122bc */
    case 0x30100: return (UINT64_C(0x0020000000000000) >> bit)&1; /* 0xd125e4 */
    case 0x30400: return (UINT64_C(0x000007f103f3fd00) >> bit)&1; /* 0xd123f4 */
    case 0x30800: return (UINT64_C(0x0000064f1ffffd00) >> bit)&1; /* 0xd125e4 */
    case 0x30900: return (UINT64_C(0x00000000001dc3d5) >> bit)&1; /* 0xd125e4 */
    case 0x30a00: return (UINT64_C(0x0000001f0004fd00) >> bit)&1; /* 0xd12554 */
    case 0x30b00: return (UINT64_C(0x000077710031fd00) >> bit)&1; /* 0xd124ac */
    case 0x38900: return (UINT64_C(0x0008000000000000) >> bit)&1; /* 0xd124ac */
    case 0x39000: return (UINT64_C(0x0000000000da0001) >> bit)&1; /* 0x25dc08 */
    case 0x3a000: return (UINT64_C(0x00780000000021c0) >> bit)&1; /* 0xd12554, 0xd125e4 */
    case 0x3ac00: return (UINT64_C(0x0000000000000004) >> bit)&1; /* 0xd125e4 */
    default:return false;
    }
}
