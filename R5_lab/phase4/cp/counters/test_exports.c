/* SPDX-License-Identifier: GPL-2.0-only */
struct dentry { int test; };
static struct dentry dir;
static int ready;
struct dentry *debugfs_create_dir(const char *name, struct dentry *p) {
    assert(!p && !strcmp(name,"r5_cp_counts"));
    return &dir;
}
struct dentry *debugfs_create_u32(const char *name, unsigned short mode, struct dentry *p, u32 *ptr) {
    assert(p==&dir && mode==0400);
    assert((!strcmp(name,"inflight") && ptr==&inflight_count) ||
           (!strcmp(name,"retained") && ptr==&retained_count) ||
           (!strcmp(name,"faulted") && ptr==&faulted));
    ++ready;
    return &dir;
}
struct dentry *debugfs_create_u64(const char *name, unsigned short mode, struct dentry *p, u64 *ptr) {
    assert(p==&dir && mode==0400);
    assert((!strcmp(name,"accepted") && ptr==&accepted) ||
           (!strcmp(name,"released") && ptr==&released) ||
           (!strcmp(name,"sync_rejected") && ptr==&rejected));
    ++ready;
    return &dir;
}
