/* SPDX-License-Identifier: GPL-2.0-or-later
 * The VM has 2 GiB of extra application RAM for the offline rootfs. Map its
 * CPU view both in Normal memory and at the corresponding 32-bit AXI
 * address in an otherwise reserved part of guest DDR. This is an alias to
 * the same private pages, not a copy or a descriptor rewrite. */
static void r5_ddr_mirror(MemoryRegion *sysmem,Object *owner,MemoryRegion *ram){
    if(!g_getenv("R5_AP_ALIAS"))return;
    const uint64_t src=UINT64_C(0x540000000),dst=UINT64_C(0x440000000);
    uint64_t n=UINT64_C(0x80000000);
    if(memory_region_size(ram)<src-UINT64_C(0x40000000)+n)error_report("insufficient guest memory");
    else{
        MemoryRegion *alias=g_new0(MemoryRegion,1);
        memory_region_init_alias(alias,owner,"r5-ap-axi-view",ram,src-UINT64_C(0x40000000),n);
        memory_region_add_subregion_overlap(sysmem,dst,alias,2);
        fprintf(r5_gfx->trace,"AXI_ALIAS low=%"PRIx64" high=%"PRIx64" size=%"PRIx64"\n",dst,src,n);
    }
}
