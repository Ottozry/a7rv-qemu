/* SPDX-License-Identifier: GPL-2.0-or-later
 * Passive 4.00 C_Imager::SetExposure and IMX451 register stream.
 * Include beside cp-exposure.inc. No extra memory transactions.
 * The original 0x1184b8e table contains {u16 address,u8 value,u8 flags}.
 * Keep the request and limits separate from the eventual serial transfer.
 */
    if (cpu < 4 && ((pc >= 0x3831cc && pc <= 0x38322a) ||
                    (va >= 0x1184b8c && va < 0x1184bee))) {
        unsigned imclass = 0;
        if (pc == 0x3831cc || pc == 0x3831de || pc == 0x3831e8 ||
            pc == 0x3831d2 || pc == 0x3831da || pc == 0x3831dc)
            imclass = 1;  /* request +0/+6/+4, then optional debug controls */
        else if (pc == 0x38321a || pc == 0x38321e || pc == 0x383222)
            imclass = 2;  /* E4, C6 and C2 in the active drive descriptor */
        else if (va >= 0x1184bd0 && va < 0x1184bee)
            imclass = qemu_plugin_mem_is_store(mi) ? 3 : 4;
        else if (qemu_plugin_mem_is_store(mi))
            imclass = 5;
        if (imclass) {
            static unsigned imseen[4][6];
            unsigned index = ++imseen[cpu][imclass];
            if (index <= 16384 || !(index & (index - 1))) {
                unsigned shift = qemu_plugin_mem_size_shift(mi);
                qemu_plugin_mem_value val = qemu_plugin_mem_get_value(mi);
                uint64_t value = shift == 0 ? val.data.u8 : shift == 1 ? val.data.u16 :
                                 shift == 2 ? val.data.u32 : val.data.u64;
                fprintf(out,"%u %u %x imx_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %u\n",
                        stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi) ? 'W' : 'R',
                        pc,va,value,g_get_monotonic_time(),imclass,shift,index);
            }
        }
    }
