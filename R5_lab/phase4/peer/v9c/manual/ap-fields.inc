/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional read-only include inside ap-watch.c:event(), after dial_args.
 * The two 4.00 callbacks have exactly one direct call site each.
 * Validate the BL in the current guest address space before sampling
 * the fields read by this invocation. No writes or routing to a device.
 */
if ((k == 16 || k == 17) && seen < 128 && v->seen[3] && v->buf) {
    const bool tv = k == 17;
    uint64_t ret = value(v,3);
    uint64_t base = ret - (tv ? 0x1ba9128 : 0x1ba9078);
    uint32_t expected = tv ? 0x97ff1de3u : 0x97ff1d8bu;
    if (!(base & 4095) && base >= 0x10000 && base < 0x7ff0000000ULL) {
        uint32_t insn = 0;
        g_byte_array_set_size(v->buf,0);
        if (qemu_plugin_read_memory_vaddr(ret - 4,v->buf,4) && v->buf->len == 4)
            memcpy(&insn,v->buf->data,4);
        if (GUINT32_FROM_LE(insn) == expected) {
            /* Model offsets relative to +07effa98 from each accessor.
             * w0 at 1b70940 / 1b70730 selects the jump table. The three
             * following gate words are tested at index 4 (M). The bytes
             * at +4f20a0,+4f20a1,+4f20a6 guard TV, alternate TV, AV.
             */
            static const struct { const char *name; unsigned off,len; } marks[] = {
                {"selector",0x35118,4},   /* 28c0ae8 */
                {"m0",0x54f8,4},          /* 28a0c0c */
                {"m1",0x5518,4},          /* 28a0c34 */
                {"m2",0xab060,4},         /* 28d92cc */
                {"dispatch",0x8c948,4},   /* 28cdca8 */
                {"swap",0x23580,4},       /* 28b1364 */
                {"route",0x154a0,4},      /* 28a4df4 */
                {"tv_kind",0x204b0,4},    /* 28adc68 */
                {"iso_request",0x205b8,4},/* 28add30 */
                {"tv_block",0x4f20a0,1},  /* 28f2960 */
                {"tv_alt",0x4f20a1,1},    /* 28f2974 */
                {"av_block",0x4f20a6,1},  /* 28f29d8 */
                {"shift",0x4f1eb9,1},     /* 28f0358 */
                {"tv_requests",0xd880,4}, /* 28a3d18 */
                {"av_requests",0xd8c0,4}, /* 28a3d68 */
            };
            GString *row = g_string_new(NULL);
            for (unsigned j = 0; j < G_N_ELEMENTS(marks); j++) {
                uint32_t word = 0;
                uint64_t p = base + 0x7effa98 + marks[j].off;
                g_byte_array_set_size(v->buf,0);
                if (qemu_plugin_read_memory_vaddr(p,v->buf,marks[j].len)
                    && v->buf->len == marks[j].len) {
                    memcpy(&word,v->buf->data,marks[j].len);
                    g_string_append_printf(row," %s=%x",marks[j].name,GUINT32_FROM_LE(word));
                } else {
                    g_string_append_printf(row," %s=?",marks[j].name);
                }
            }
            fprintf(out,"%"PRId64" %u dial_fields %s step=%x kind=%x%s\n",
                    (int64_t)g_get_monotonic_time(),cpu,probes[k].label,
                    (unsigned)value(v,1),(unsigned)value(v,2),row->str);
            g_string_free(row,TRUE);
        }
    }
}
