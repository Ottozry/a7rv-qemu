/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 camera parameter stores/loads with constant offsets from 758c38
 * through 761e80, plus 259250..25934a and 25e5cc..25e62c. Each bit selects one 32-bit register within a 256 byte
 * page. Comments give first observed static access site, not a TB hit.
 * Register selection is not a claim about the ISP transfer function.
 */
static bool head_param_b(unsigned off)
{
    unsigned bit=(off&255)/4;
    switch(off&~255u){
    case 0x4000: return (UINT64_C(0x000000000ffff73f) >> bit)&1; /* 761baa */
    case 0x4200: return (UINT64_C(0x000000000000bfff) >> bit)&1; /* 760850 */
    case 0x4400: return (UINT64_C(0x00000000000000f1) >> bit)&1; /* 7602ea */
    case 0x4500: return (UINT64_C(0x00000001fe01ffff) >> bit)&1; /* 760316 */
    case 0x4600: return (UINT64_C(0x000000003fffffff) >> bit)&1; /* 76051e */
    case 0x4800: return (UINT64_C(0xffdfffffffff3fff) >> bit)&1; /* 75dc32 */
    case 0x4900: return (UINT64_C(0xff4f7fffffffff77) >> bit)&1; /* 75dd0c */
    case 0x4a00: return (UINT64_C(0x000000000000ffff) >> bit)&1; /* 75ec64 */
    case 0x4b00: return (UINT64_C(0x0000ffffffffffff) >> bit)&1; /* 75ed24 */
    case 0x4c00: return (UINT64_C(0x1fffffffffffffff) >> bit)&1; /* 75e19e */
    case 0x4d00: return (UINT64_C(0x1fffffffffffffff) >> bit)&1; /* 75e520 */
    case 0x4e00: return (UINT64_C(0x1fffffffffffffff) >> bit)&1; /* 75e8a4 */
    case 0x5000: return (UINT64_C(0x0000000000000005) >> bit)&1; /* 7592c6 */
    case 0x5100: return (UINT64_C(0x0000000ffffd1fff) >> bit)&1; /* 7592ae */
    case 0x5200: return (UINT64_C(0x0000000000000fef) >> bit)&1; /* 761d9a */
    case 0x5300: return (UINT64_C(0x0000007ff9ffffff) >> bit)&1; /* 75adf4 */
    case 0x5400: return (UINT64_C(0x00007ff0ffffffff) >> bit)&1; /* 75b444 */
    case 0x5500: return (UINT64_C(0x00000000ffffffff) >> bit)&1; /* 75bb20 */
    case 0x5600: return (UINT64_C(0x00000000ffffffff) >> bit)&1; /* 75c16c */
    case 0x5800: return (UINT64_C(0x00000000007fffff) >> bit)&1; /* 759dc8 */
    case 0x5c00: return (UINT64_C(0x0381f7fff1cc2ff3) >> bit)&1; /* 7595cc */
    case 0x5d00: return (UINT64_C(0x08c7800000004377) >> bit)&1; /* 7595da */
    case 0x5e00: return (UINT64_C(0x0000003fff7800ff) >> bit)&1; /* 759ad6 */
    case 0x6000: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 7609f8 */
    case 0x6100: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 760c18 */
    case 0x6200: return (UINT64_C(0x003ffc00000fffff) >> bit)&1; /* 760f18 */
    case 0x6600: return (UINT64_C(0xfffffffffffffff0) >> bit)&1; /* 758c4c */
    case 0x6800: return (UINT64_C(0x000000000000003f) >> bit)&1; /* 75a01c */
    case 0x6900: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 75a072 */
    case 0x6a00: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 75a378 */
    default:return false;
    }
}
