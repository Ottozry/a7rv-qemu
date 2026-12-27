/* SPDX-License-Identifier: GPL-2.0-or-later
 * Include after ui-watch.h in pair/ap-watch.c, and in event() after '@':
 * if (probes[k].label[0]=='$'){menu_event9(cpu,v,k);return;}
 * Read-only. Rows in osal.tsv: host_us cpu menu label pc value address caller.
 * An open event is an attempted navigation. Require a separate screen receipt.
 */
static void menu_event9(unsigned cpu, struct View *v, unsigned k)
{
    const unsigned pc=probes[k].offset;
    if(__atomic_fetch_add(&hits[k],1,__ATOMIC_RELAXED)>=512)return;
    uint64_t caller=0,fp=value(v,5),addr=0;
    if(!ui_words9(v,fp+8,&caller,sizeof caller))return;
    /* 18efcd8 has three direct callers. Select 18f4504 and its MENU caller.
     * 18f4424 saves its own caller in the older frame, at [FP+8]. */
    if(pc>=0x18efcf4 && pc<=0x18efd98){
        uint64_t parent_fp;
        if((caller&4095)!=0x508 || !ui_words9(v,fp,&parent_fp,sizeof parent_fp) ||
           !ui_words9(v,parent_fp+8,&caller,sizeof caller))return;
    }
    if(pc<0x1b70000 && (caller&4095)!=0xfec)return;
    uint32_t word=0;
    switch(pc){
    case 0x1b70fec: word=(uint32_t)value(v,0);break;
    case 0x18f4508: word=(uint32_t)value(v,0)&255;break;
    case 0x1b70fb0: /* 25578a0 alternate path */
    case 0x18f4484: /* 186c warning path */
        break;
    case 0x1b70fa0:
        addr=value(v,1);
        if(!ui_words9(v,addr,&word,4))return;
        break;
    default:
        addr=value(v,0)+(pc==0x18f4460 ? 0x14u : 0u);
        if(!ui_words9(v,addr&~UINT64_C(3),&word,4))return;
        if(pc==0x1b70f70 || pc==0x18f4460 || pc==0x18efd98)
            word=(word>>((unsigned)(addr&3)*8))&255;
        else if(addr&3)return;
        break;
    }
    fprintf(out,"%"PRId64" %u menu %s %x %x %"PRIx64" %"PRIx64"\n",
            g_get_monotonic_time(),cpu,probes[k].label+1,pc,word,addr,caller);
}
