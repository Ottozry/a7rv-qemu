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
#ifdef R5_LIVE
    const char *camera_port=g_getenv("R5_VIEW_FD");
    int camera=camera_port?atoi(camera_port):-1;
    if(camera<3 || fstat(camera,&st) || st.st_size!=0x400000 ||
       !S_ISREG(st.st_mode) || st.st_nlink){
        error_report("missing virtual CMOS memory");
        exit(1);
    }
    void *bridge=mmap(NULL,0x400000,PROT_READ|PROT_WRITE,MAP_SHARED,camera,0);
    if(bridge==MAP_FAILED){
        error_report("virtual CMOS memory unavailable");
        exit(1);
    }
    r5_imaging_attach(bridge);
#ifdef R5_CARD
#include "limits8.h"
    const char *port=g_getenv("R5_CARD_FD");
    int media=port?atoi(port):-1;
    if(media<3 || fstat(media,&st) || st.st_size!=CARD_PORT8 ||
       !S_ISREG(st.st_mode) || st.st_nlink){
        error_report("missing virtual media port");
        exit(1);
    }
    /* Only the first 8 MiB are guest-visible. Two private decode buffers
       follow in the host mapping. */
    void *card=mmap(NULL,CARD_PORT8,PROT_READ|PROT_WRITE,MAP_SHARED,media,0);
    if(card==MAP_FAILED){
        error_report("virtual media port unavailable");
        exit(1);
    }
    MemoryRegion *port_ram=g_new0(MemoryRegion,1);
    memory_region_init_ram_ptr(port_ram,owner,"r5-media-port",0x800000,card);
    memory_region_add_subregion_overlap(sysmem,UINT64_C(0x5e1000000),port_ram,4);
    r5_card_attach(card);
#endif
#endif
    memory_region_add_subregion_overlap(sysmem, UINT64_C(0x5e0000000), mr, 4);
}
