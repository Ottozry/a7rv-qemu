/* SPDX-License-Identifier: GPL-2.0-only
 * b2686a / b26898 / b268f2. On-chip ARM image window has 0x17fd0
 * bytes and twelve tail words cleared separately by the CP. Leave all
 * programming to the stock driver. No reset release or ready flag here.
 */
static void r5_localram_b(MachineState *m)
{
    MemoryRegion *mem=g_new0(MemoryRegion,1);
    memory_region_init_ram_flags_nomigrate(mem,OBJECT(m),"r5-arm-local",0x18000,0,&error_fatal);
    memory_region_add_subregion(get_system_memory(),0xf8000000,mem);
    /* b1b606 clears the separate shared buffer using b26c16's length.
     * b26b62/b26c60 place 0xc0/0x40-byte descriptors at its start. */
    MemoryRegion *buf=g_new0(MemoryRegion,1);
    memory_region_init_ram_flags_nomigrate(buf,OBJECT(m),"r5-arm-shared",0x20000,0,&error_fatal);
    memory_region_add_subregion(get_system_memory(),0xf8100000,buf);
    /* CP device table e52230 and e5251c, also used by the on-chip
     * program at 107fe80. Keep these banks distinct from system DDR
     * and the 3fe... image SRAM. No CPU or transfer starts here. */
    static const char *const znames[]={"r5-zpd0","r5-zpd1","r5-zpd-work"};
    for(unsigned i=0;i<3;i++){
        MemoryRegion *ram=g_new0(MemoryRegion,1);
        memory_region_init_ram_flags_nomigrate(ram,OBJECT(m),znames[i],
                          i==2?0x40000:0x100000,0,&error_fatal);
        memory_region_add_subregion(get_system_memory(),0xf8200000u+i*0x100000u,ram);
    }
    /* Four-column 4.00 mapping at cad120/140. Image addresses
     * 3fe000000 and 3fe800000 each span five MiB. The 3 MiB gap
     * stays unmapped. No initial image data or completion injected. */
    static const char *const names[]={"r5-image-sram0","r5-image-sram1"};
    for(unsigned i=0;i<2;i++){
        MemoryRegion *ram=g_new0(MemoryRegion,1);
        memory_region_init_ram_flags_nomigrate(ram,OBJECT(m),names[i],0x500000,0,&error_fatal);
        memory_region_add_subregion(get_system_memory(),0xfe000000u+i*0x800000u,ram);
    }
}
