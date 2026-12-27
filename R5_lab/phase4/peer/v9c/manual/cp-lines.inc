/* SPDX-License-Identifier: GPL-2.0-or-later
 * Passive 4.00 ImagerDrvParam_IMX451 mode setup. No timing changes or
 * extra memory accesses, only log loads/stores executed by the original.
 */
    if (cpu < 4 && pc >= 0x1312b2 && pc <= 0x13148a) {
        unsigned clkclass = 0;
        switch (pc) {
        case 0x1312b2: case 0x1312b4: case 0x1312b6: case 0x1312b8:
        case 0x13137e: case 0x131382: case 0x13138e: case 0x13139a:
            clkclass = 9;
            break;
        case 0x131318: case 0x131320: case 0x131346: case 0x131372:
        case 0x13137c: case 0x1313b4: case 0x1313b8: case 0x131442:
        case 0x131474: case 0x13148a:
            clkclass = 10;
            break;
        }
        if (clkclass) {
            static unsigned clkseen[4];
            unsigned index = ++clkseen[cpu];
            if (index <= 8192) {
                unsigned shift = qemu_plugin_mem_size_shift(mi);
                qemu_plugin_mem_value val = qemu_plugin_mem_get_value(mi);
                uint64_t value = shift == 0 ? val.data.u8 : shift == 1 ? val.data.u16 :
                                 shift == 2 ? val.data.u32 : val.data.u64;
                fprintf(out,"%u %u %x imx_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %u\n",
                        stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi) ? 'W' : 'R',
                        pc,va,value,g_get_monotonic_time(),clkclass,shift,index);
            }
        }
    }
