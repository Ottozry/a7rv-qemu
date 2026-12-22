/* SPDX-License-Identifier: GPL-2.0-only */
static int member(const char *name, const void *p, int wide)
{
    static u32 seen[GROUP_LIMIT];
    if (name[0]!='g' || strlen(name)!=4 || name[1]<'0' || name[1]>'9' || name[2]<'0' || name[2]>'9') return 0;
    u32 i=(name[1]-'0')*10u + name[2]-'0';
    assert(i < GROUP_LIMIT);
    const char *fields="sdcbh";
    const void *values[] = {&bins[i].source, &bins[i].destination, &bins[i].command, &bins[i].bytes, &bins[i].hits};
    for (int j=0; j<5; ++j) {
        if (fields[j]!=name[3]) continue;
        assert(wide==(j==4) && p==values[j] && !(seen[i] & (1u<<j)));
        seen[i] |= 1u<<j;
        return 1;
    }
    return 0;
}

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
    assert(member(name,ptr,0) || (!strcmp(name,"groups") && ptr==&groups) ||
           (!strcmp(name,"inflight") && ptr==&inflight_count) ||
           (!strcmp(name,"retained") && ptr==&retained_count) ||
           (!strcmp(name,"faulted") && ptr==&faulted));
    ++ready;
    return &dir;
}
struct dentry *debugfs_create_u64(const char *name, unsigned short mode, struct dentry *p, u64 *ptr) {
    assert(p==&dir && mode==0400);
    assert(member(name,ptr,1) || (!strcmp(name,"bytes1504") && ptr==&bytes1504) ||
           (!strcmp(name,"observed1504") && ptr==&observed1504) ||
           (!strcmp(name,"channel1504") && ptr==&channel1504) ||
           (!strcmp(name,"ungrouped") && ptr==&ungrouped) ||
           (!strcmp(name,"recorded") && ptr==&recorded) ||
           (!strcmp(name,"accepted") && ptr==&accepted) ||
           (!strcmp(name,"released") && ptr==&released) ||
           (!strcmp(name,"sync_rejected") && ptr==&rejected));
    ++ready;
    return &dir;
}
