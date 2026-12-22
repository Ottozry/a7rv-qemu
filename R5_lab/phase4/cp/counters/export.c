/* SPDX-License-Identifier: GPL-2.0-only */
/* Observability for a QEMU-only, permanent ARM64 guest transport.
 * Public prototypes from linux/v4.9/include/linux/debugfs.h.
 * Only aggregate counters. No requests or response generation. */
struct dentry;
extern struct dentry *debugfs_create_dir(const char *, struct dentry *);
extern struct dentry *debugfs_create_u64(const char *, unsigned short, struct dentry *, u64 *);
extern struct dentry *debugfs_create_u32(const char *, unsigned short, struct dentry *, u32 *);

static int ok_node(struct dentry *d)
{
    return d != 0 && (unsigned long)d < (unsigned long)-4095;
}
static void r5_export_counts(void)
{
    struct dentry *dir = debugfs_create_dir("r5_cp_counts", 0);
    if (!ok_node(dir)) {
        printk("\0014R5_CP_COUNTERS ready=0\n");
        return;
    }
    int ok = 1;
    ok &= ok_node(debugfs_create_u64("accepted", 0400, dir, &accepted));
    ok &= ok_node(debugfs_create_u64("released", 0400, dir, &released));
    ok &= ok_node(debugfs_create_u64("sync_rejected", 0400, dir, &rejected));
    ok &= ok_node(debugfs_create_u32("retained", 0400, dir, &retained_count));
    ok &= ok_node(debugfs_create_u32("inflight", 0400, dir, &inflight_count));
    ok &= ok_node(debugfs_create_u32("faulted", 0400, dir, &faulted));
    printk("\0016R5_CP_COUNTERS ready=%d aggregate_only=1\n", ok);
}
