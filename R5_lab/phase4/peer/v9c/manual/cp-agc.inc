/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional passive companion to cp-imager.inc, 4.00 IMX451 SetRead.
 * Log the actual request and limits as well as the original AGD and
 * Mconv register writes. Hardware transfer still needs P2S evidence.
 */
    if (cpu < 4 && pc >= 0x38363a && pc <= 0x3836d2) {
        unsigned agclass = 0;
        if (pc == 0x38363a || pc == 0x3836b6)
            agclass = 6;  /* ReadRsvParam +2 AGC and +6 Mconv */
        else if (pc == 0x383642 || pc == 0x38364a)
            agclass = 7;  /* descriptor +ca / +ce */
        else if (pc == 0x38367e || pc == 0x383696 ||
                 pc == 0x3836a0 || pc == 0x3836b4 || pc == 0x3836d2)
            agclass = 8;  /* shadow values for 2e/2f, 30/31 and 2d */
        if (agclass) {
            static unsigned agseen[4][3];
            unsigned index = ++agseen[cpu][agclass - 6];
            if (index <= 16384 || !(index & (index - 1))) {
                unsigned shift = qemu_plugin_mem_size_shift(mi);
                qemu_plugin_mem_value val = qemu_plugin_mem_get_value(mi);
                uint64_t value = shift == 0 ? val.data.u8 : shift == 1 ? val.data.u16 :
                                 shift == 2 ? val.data.u32 : val.data.u64;
                fprintf(out,"%u %u %x imx_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %u\n",
                        stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi) ? 'W' : 'R',
                        pc,va,value,g_get_monotonic_time(),agclass,shift,index);
            }
        }
    }
