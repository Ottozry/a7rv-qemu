/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional read-only instrumentation for the 4.00 CP plugin's mem callback.
 * The caller supplies pc, va, mi, task[], cpu, out and stamp().  Append
 * before the CamCoreL0 condition, outside its unrelated sampling budget.
 * Only already-executed loads/stores are read, with no extra guest access.
 */
    if (cpu < 4 && ((task[cpu] == 0x19d82e4 && pc >= 0x860d36 && pc <= 0x861c3a) ||
                    (task[cpu] == 0x19d90a4 && pc >= 0x33e1ae && pc <= 0x33ed6c))) {
        static const uint32_t sites[] = {
            0x33e1ae, 0x33ec24, 0x33ed6c, /* CP business request writers */
            0x860d36, 0x860d3a, 0x860d54, /* ISO input, copy, override */
            0x8613d2, 0x8613d8, 0x8613e0, 0x86142a, /* Av accumulator */
            0x861c02, 0x861c06, 0x861c0c, 0x861c14, 0x861c28, 0x861c3a
        };
        static struct {
            uint64_t va;
            uint32_t data, count;
        } hist[4][G_N_ELEMENTS(sites)];
        for (unsigned i = 0; i < G_N_ELEMENTS(sites); ++i) {
            if (pc != sites[i]) continue;
            unsigned z = qemu_plugin_mem_size_shift(mi);
            qemu_plugin_mem_value word = qemu_plugin_mem_get_value(mi);
            uint32_t x = z == 0 ? word.data.u8 :
                         z == 1 ? word.data.u16 : word.data.u32;
            unsigned seq = ++hist[cpu][i].count;
            if (seq <= 4 || !(seq & (seq-1)) || hist[cpu][i].data != x ||
                hist[cpu][i].va != va || i < 3) {
                fprintf(out, "%u %u %x ae_%c %x %"PRIx64" %x %"PRId64" %u %u\n",
                        stamp(), cpu, task[cpu],
                        qemu_plugin_mem_is_store(mi) ? 'W' : 'R',
                        pc, va, x, g_get_monotonic_time(), z, seq);
            }
            hist[cpu][i].va = va;
            hist[cpu][i].data = x;
            break;
        }
    }
