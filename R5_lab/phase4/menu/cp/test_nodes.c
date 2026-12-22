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
