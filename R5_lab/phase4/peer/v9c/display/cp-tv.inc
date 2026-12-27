/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional 4.00 display observer. Append beside cp-ui.inc in event().
 * Only records values of actual guest RAM transactions. No memory reads,
 * register access, CPU edits, command or response injection.
 * ms cpu tcb view pc va value host_us ordinal bytes R/W
 *
 * 6293be -> 62ce32 selects Tv[slot & 31] at 169fe54 + 44 * i.
 * 629496 -> 62d4ec selects Av[slot & 31] at 16a0bb4 + 12 * i.
 * Cursors are stored separately at 16a04d4 and 16a0e34.
 */
if ((va>=0x169fe54 && va<0x16a03d4) || (va>=0x16a0bb4 && va<0x16a0d34) ||
    va==0x16a04d4 || va==0x16a0e34) {
    bool view_wr=qemu_plugin_mem_is_store(mi);
    unsigned view_id=0;
    if (view_wr) {
        view_id=va==0x16a04d4 ? 1 : va==0x16a0e34 ? 2 : va<0x16a03d4 ? 3 : 4;
    } else {
        switch (pc) {
        case 0x6212e0: view_id=5; break; /* Tv validation byte +1a */
        case 0x6212e6: view_id=6; break; /* Tv numerator u16 */
        case 0x6212ce: view_id=7; break; /* Tv denominator u32 */
        case 0x62132c: view_id=8; break; /* Tv format +1b */
        case 0x61b738: view_id=9; break; /* Av validation byte +a */
        case 0x61b73e: view_id=10; break; /* Av hundredths u16 */
        }
    }
    if (view_id) {
        static unsigned view_count[11];
        unsigned n=++view_count[view_id], shift=qemu_plugin_mem_size_shift(mi);
        if (n<=4096 || !(n&(n-1))) {
            qemu_plugin_mem_value v=qemu_plugin_mem_get_value(mi);
            uint64_t x=shift==0?v.data.u8:shift==1?v.data.u16:
                       shift==2?v.data.u32:v.data.u64;
            fprintf(out,"%u %u %x view %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %c\n",
                    stamp(),cpu,task[cpu],pc,va,x,g_get_monotonic_time(),n,
                    1u<<shift,view_wr?'W':'R');
        }
    }
}
