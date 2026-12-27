/* SPDX-License-Identifier: GPL-2.0-or-later
 * In the existing CP watch.c event() after cpu validation, immediately
 * before if(!what&&va<...). Pair builds use level 2. Read-only. Single
 * TCG thread as in watch.c. Rows: ms cpu TCB ui pc va value host_us N bytes RW.
 * All addresses are executed instructions in 4.00 cpapp-b.bin.
 */
if((pc>=0x169800 && pc<0x16b120) || (pc>=0x549b70 && pc<=0x54a840) ||
   pc==0x54c912 || pc==0x54c920 || pc==0x626c46 || pc==0xbafb46){
    unsigned ui=0;
    switch(pc){
    case 0x549f1a: ui=1; break;  /* initialize pin handle */
    case 0x54a7ba: ui=2; break;  /* NotifyOutputChange info count */
    case 0x54a7e0: ui=3; break;  /* requested devices */
    case 0x54a818: ui=4; break;  /* output width */
    case 0x54a81c: ui=5; break;  /* output height */
    case 0x54a460: ui=6; break;  /* first mask consumed by OsdPinIF */
    case 0x54a03a: ui=7; break;  /* on connect, pending count */
    case 0x54a532: ui=8; break;  /* live FBM callback pointer */
    case 0xbafb46: ui=9; break;  /* registered CpApp callback */
    case 0x169974: ui=10; break; /* sends id 3 */
    case 0x16a920: ui=11; break; /* processMsgMix id */
    case 0x16b112: ui=12; break; /* fbChange set by FBM */
    case 0x16a30c: ui=13; break; /* fbChange tested */
    case 0x16a366: ui=14; break; /* selected target mask */
    case 0x16a3ec: ui=15; break; /* Init out */
    case 0x16a4cc: ui=16; break; /* zero selects drawWidgetNotDraw */
    case 0x626c46: ui=17; break; /* visibility after guest's copy */
    case 0x54c912: ui=18; break; /* GPE ring count and flags */
    case 0x54c920: ui=19; break; /* GPE ring command load address / 4 */
    }
    if(ui){
        static unsigned ucount[20];
        static uint32_t uprev[20];
        unsigned n=++ucount[ui],z=qemu_plugin_mem_size_shift(mi);
        qemu_plugin_mem_value v=qemu_plugin_mem_get_value(mi);
        uint32_t x=z==0?v.data.u8:z==1?v.data.u16:z==2?v.data.u32:(uint32_t)v.data.u64;
        if(n<=24 || !(n&(n-1)) || (x!=uprev[ui] && n<4096) ||
                (ui==11 && x==3) || ui==12 || ui==15)
            fprintf(out,"%u %u %x ui %x %"PRIx64" %x %"PRId64" %u %u %c\n",
                stamp(),cpu,task[cpu],pc,va,x,g_get_monotonic_time(),n,1u<<z,
                qemu_plugin_mem_is_store(mi)?'W':'R');
        uprev[ui]=x;
    }
}
