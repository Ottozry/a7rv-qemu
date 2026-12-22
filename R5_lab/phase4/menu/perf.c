/* SPDX-License-Identifier: GPL-2.0-or-later
 * QEMU v7 plugin API. Count executions per guest userspace translation-block
 * start. No data reads, no firmware changes, no event delivery. */
#include <qemu-plugin.h>
#include <stdio.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
static GMutex mutex;
static GHashTable *blocks;
static FILE *out;
static uint64_t dropped;
static void translate(struct qemu_plugin_tb *tb, void *opaque) {
    (void)opaque;
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
#ifdef R5_AV_PERF
    /* A separate, opt-in diagnostic of the 4.00 LIRO scheduling path.
     * Include kernel time on the same CPU. No guest data access. */
    if (!((pc>=UINT64_C(0xffffffc001000000) && pc<UINT64_C(0xffffffc001460000)) ||
          (pc>=UINT64_C(0xffffff8008080000) && pc<UINT64_C(0xffffff8008800000)))) return;
#else
    if (pc < UINT64_C(0x7c00000000) || pc >= UINT64_C(0x8000000000)) return;
#endif
    gpointer key=GSIZE_TO_POINTER((gsize)pc);
    g_mutex_lock(&mutex);
    struct qemu_plugin_scoreboard *sc=g_hash_table_lookup(blocks,key);
    if (!sc) {
        if (g_hash_table_size(blocks)>=500000) {
            ++dropped;
            g_mutex_unlock(&mutex);
            return;
        }
        sc=qemu_plugin_scoreboard_new(sizeof(uint64_t));
        g_hash_table_insert(blocks,key,sc);
    }
    g_mutex_unlock(&mutex);
    qemu_plugin_register_vcpu_tb_exec_inline_per_vcpu(tb,QEMU_PLUGIN_INLINE_ADD_U64,
                                                      qemu_plugin_scoreboard_u64(sc),1);
}
static void finish(void *opaque) {
    (void)opaque;
    GHashTableIter it;
    gpointer pc,sc;
    g_hash_table_iter_init(&it,blocks);
    while (g_hash_table_iter_next(&it,&pc,&sc)) {
        uint64_t count=qemu_plugin_u64_sum(qemu_plugin_scoreboard_u64(sc));
#ifdef R5_AV_PERF
        if(count>=100) {
            fprintf(out,"%" PRIxPTR " %" PRIu64,(uintptr_t)pc,count);
            for(unsigned cpu=0;cpu<4;cpu++)
                fprintf(out," %"PRIu64,qemu_plugin_u64_get(qemu_plugin_scoreboard_u64(sc),cpu));
            fputc('\n',out);
        }
#else
        if(count) fprintf(out,"%" PRIxPTR " %" PRIu64 "\n",(uintptr_t)pc,count);
#endif
        qemu_plugin_scoreboard_free(sc);
    }
    fprintf(out,"# blocks=%u dropped=%" PRIu64 "\n",g_hash_table_size(blocks),dropped);
    fclose(out);
    g_hash_table_destroy(blocks);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                         int argc,char **argv) {
    (void)argc; (void)argv;
#ifdef R5_AV_PERF
    const char *file=getenv("R5_DISPATCH_COUNTS");
#else
    const char *file=getenv("R5_GFX_PERF");
#endif
    if (!info->system_emulation || !file || !*file || !(out=fopen(file,"w"))) return -1;
    setvbuf(out,NULL,_IOFBF,1024*1024);
    blocks=g_hash_table_new(g_direct_hash,g_direct_equal);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
