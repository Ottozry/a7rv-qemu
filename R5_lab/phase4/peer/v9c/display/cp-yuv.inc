/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional level-2 observations for cpapp-b.bin 4.00. Append beside
 * cp-ui.inc in event(), before the VA rejection. No guest read or write.
 * ms cpu tcb yuv pc va value host_us ordinal bytes R/W
 * Per-site cap: initial 512 then powers of two. Preserve holes on replay.
 */
if ((pc>=0x1f5fd0 && pc<0x1f7080) || (pc>=0x526500 && pc<0x526f00) ||
    (pc>=0x5460c4 && pc<=0x546260) || (pc>=0x550940 && pc<=0x550a1c) ||
    (pc>=0x6a8588 && pc<=0x6aa882) || (pc>=0x6b1322 && pc<=0x6b61ac) ||
    pc==0x6a3088 || pc==0xb89c36 || pc==0xb9ac48 ||
    pc==0xb9b1ac || pc==0x16bfd6) {
    unsigned yu=0;
    switch (pc) {
    case 0x1f6fba: yu=1; break;  /* VdfYcPinManager, 1000/0102 */
    case 0x1f6fbc: yu=2; break;
    case 0x1f6fbe: yu=3; break;
    case 0x1f7004: yu=4; break;
    case 0x1f7006: yu=5; break;  /* [message+24,+28] as seen by guest */
    case 0x1f7070: yu=6; break;
    case 0x6b1322: yu=7; break;  /* PinMemMgrCmdPinSend route */
    case 0x6a8588: yu=8; break;  /* DevCmdPinSend 2001/f01a, +4 */
    case 0x6a8614: yu=9; break;  /* registered pin base + offset */
    case 0x6a8616: yu=10; break;
    case 0x6a8618: yu=11; break;
    case 0x6aa450: yu=12; break; /* DevCmdUpdateYuvPin 2001/0500 */
    case 0x6aa454: yu=13; break;
    case 0x6aa458: yu=14; break;
    case 0x1f5fda: yu=15; break; /* metadata tag 0x0c, byte 5 */
    case 0x6aa68a: yu=16; break; /* metadata tag 0x01, byte 6 */
    case 0x6aa702: yu=17; break;
    case 0x6aa882: yu=18; break;
    case 0x6b617a: yu=19; break; /* SubsystemAccessor field 6c18..6c24 */
    case 0x6b617c: yu=20; break;
    case 0x6b6186: yu=21; break;
    case 0x6b618c: yu=22; break;
    case 0x6b619a: yu=23; break;
    case 0x6b619c: yu=24; break;
    case 0x6b61a6: yu=25; break;
    case 0x6b61ac: yu=26; break;
    case 0x526508: yu=27; break; /* VPH command, 20 OSD, 22 YUV */
    case 0x52689e: yu=28; break;
    case 0x5268ba: yu=29; break;
    case 0x526e50: yu=30; break;
    case 0xb89c36: yu=31; break;
    case 0xb9ac48: yu=32; break;
    case 0xb9b1ac: yu=33; break;
    case 0x6a3088: yu=34; break; /* VFX callback -> 90590819 */
    case 0x550944: yu=35; break; /* OSD_TRANS 2001 / 2002 */
    case 0x5509e2: yu=36; break; /* OSD_TRANS 7001 header */
    case 0x5509ec: yu=37; break; /* OSD_TRANS 7001 transfer address */
    case 0x16bfd6: yu=38; break; /* CPAPP_BE release flag */
    case 0x5460c8: case 0x546138: case 0x546260:
        if (va==0x16677d8 || va==0x1667784 || va==0x16677c4)
            yu=pc==0x5460c8 ? 39 : pc==0x546138 ? 40 : 41;
        break;
    }
    if (yu) {
        static unsigned seen_yu[42];
        unsigned n=++seen_yu[yu];
        if (n<=512 || !(n&(n-1))) {
            unsigned shift=qemu_plugin_mem_size_shift(mi);
            qemu_plugin_mem_value val_yu=qemu_plugin_mem_get_value(mi);
            uint64_t data_yu=shift==0 ? val_yu.data.u8 : shift==1 ? val_yu.data.u16 :
                             shift==2 ? val_yu.data.u32 : val_yu.data.u64;
            fprintf(out,"%u %u %x yuv %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %c\n",
                    stamp(),cpu,task[cpu],pc,va,data_yu,g_get_monotonic_time(),n,
                    1u<<shift,qemu_plugin_mem_is_store(mi)?'W':'R');
        }
    }
}
