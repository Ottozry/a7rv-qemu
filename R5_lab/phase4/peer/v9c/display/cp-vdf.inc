/* SPDX-License-Identifier: GPL-2.0-or-later
 * ILCE-7RM5 4.00. Optional append to watch.c event() next to cp-yuv.inc.
 * Observation only. No access to guest memory beyond the published event.
 * ms cpu tcb vdf pc va value host_us ordinal bytes R/W
 * Sampling after 1024 per PC. Do not interpret missing samples as zero.
 */
if ((pc>=0x1f7000 && pc<=0x1f9062) || (pc>=0x6a3980 && pc<=0x6aa7f6) ||
    pc==0x6b5f46 || pc==0x6b5f50 || pc==0x69cb3a || pc==0x69cb42) {
    unsigned obs=0;
    switch(pc){
    case 0x69cb3a: obs=1; break;  /* GetYuvReadStart, f03b2001 */
    case 0x69cb42: obs=2; break;  /* payload size 9 and tag 1 */
    case 0x1f9062: if(task[cpu]==0x19d799c)obs=3; break; /* VDF endpoints */
    case 0x6a399a: obs=4; break;  /* receiving endpoint's +594 setter */
    case 0x6b5f46: obs=5; break;  /* device data +6a43 flag read */
    case 0x6b5f50: obs=6; break;  /* flag arm / clear */
    case 0x6a7e8c: obs=7; break;  /* ReDisplay reply-route argument */
    case 0x6aa7f6: obs=8; break;  /* UpdateYuvPin reply-route argument */
    case 0x1f7426: obs=9; break;  /* descriptor count */
    case 0x1f74d4: obs=10; break; /* list record type, until type 2 */
    case 0x1f7462: obs=11; break; /* decoded type 0 */
    case 0x1f74f6: obs=12; break; /* decoded type 2 */
    case 0x1f7520: obs=13; break; /* decoded type 1 */
    case 0x1f7152: obs=14; break; /* final test before discarding empty pin */
    }
    if(obs){
        static unsigned observed[15];
        unsigned n=++observed[obs], shift=qemu_plugin_mem_size_shift(mi);
        if(n<=1024 || !(n&(n-1))){
            qemu_plugin_mem_value v=qemu_plugin_mem_get_value(mi);
            uint64_t x=shift==0?v.data.u8:shift==1?v.data.u16:
                       shift==2?v.data.u32:v.data.u64;
            fprintf(out,"%u %u %x vdf %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %c\n",
                    stamp(),cpu,task[cpu],pc,va,x,g_get_monotonic_time(),n,
                    1u<<shift,qemu_plugin_mem_is_store(mi)?'W':'R');
        }
    }
}
