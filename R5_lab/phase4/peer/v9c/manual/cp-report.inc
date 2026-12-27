/* SPDX-License-Identifier: GPL-2.0-or-later
 * 4.00 CAM_VD_LOW notification filtering. Observe executed accesses only.
 * A cache write can enter a compound 2040, not necessarily a discrete
 * notification. Check the actual bus and AppFw side before assigning it.
 */
    if (cpu < 4 && pc >= 0x892f66 && pc <= 0x893fea) {
        unsigned rclass = 0;
        switch (pc) {
        case 0x892f66: case 0x892f70: case 0x892f7a:
        case 0x893240: case 0x893242: case 0x893250:
        case 0x89325e: case 0x893270: case 0x8932d0: case 0x8932dc:
            rclass = 0x200e;
            break;
        case 0x893932: case 0x89394e: case 0x8939ce:
        case 0x89399a: case 0x8939a2: case 0x8939a8:
        case 0x8939ae: case 0x8939b4: case 0x8939ba:
            rclass = 0x201d;
            break;
        case 0x893f26: case 0x893f2e: case 0x893f3a: case 0x893f4a:
        case 0x893fa4: case 0x893fa6: case 0x893fb2:
        case 0x893fbe: case 0x893fd0: case 0x893fe4: case 0x893fea:
            rclass = 0x2036;
            break;
        }
        if (rclass) {
            static unsigned rseen[4];
            unsigned index = ++rseen[cpu];
            if (index <= 65536 || !(index & (index - 1))) {
                unsigned shift = qemu_plugin_mem_size_shift(mi);
                qemu_plugin_mem_value val = qemu_plugin_mem_get_value(mi);
                uint64_t value = shift == 0 ? val.data.u8 : shift == 1 ? val.data.u16 :
                                 shift == 2 ? val.data.u32 : val.data.u64;
                fprintf(out,"%u %u %x rep_%c %x %"PRIx64" %"PRIx64" %"PRId64" %x %u %u\n",
                        stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi) ? 'W' : 'R',
                        pc,va,value,g_get_monotonic_time(),rclass,shift,index);
            }
        }
    }
