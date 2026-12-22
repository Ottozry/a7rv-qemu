/* SPDX-License-Identifier: GPL-2.0-or-later
 * One private inherited 4 MiB memory object, outside the Linux RAM banks.
 * Never map a host path, an actual drive or the host's physical memory. */
static void r5_body_store(MemoryRegion *sysmem, Object *owner)
{
    const char *arg = g_getenv("R5_BODY_FD");
    if (!arg) return; /* DTB generation */
    int fd = atoi(arg);
    struct stat st;
    if (fd < 3 || fstat(fd, &st) || st.st_size != 0x400000 ||
        !S_ISREG(st.st_mode) || st.st_nlink != 0) {
        error_report("R5 invalid body memory");
        exit(1);
    }
    void *buf = mmap(NULL, 0x400000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (buf == MAP_FAILED) {
        error_report("R5 body memory unavailable");
        exit(1);
    }
    close(fd);
    MemoryRegion *mr = g_new0(MemoryRegion, 1);
    memory_region_init_ram_ptr(mr, owner, "r5-body-store", 0x400000, buf);
    memory_region_add_subregion_overlap(sysmem, UINT64_C(0x5e0000000), mr, 4);
}
