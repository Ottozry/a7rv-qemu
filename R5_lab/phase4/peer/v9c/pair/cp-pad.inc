/* SPDX-License-Identifier: GPL-2.0-only
 * Discrete normally-high contacts, no messages or firmware access. CP
 * input. BK4 rows 15..29 and the active-low field at offset +16.
 * Signals for the inter-board link use a disjoint set of pins.
 */
#define CP_CONTACTS9 1
#include "../manual/fg.inc"
static int enc9[2];
static struct {
    FILE *file;
    QEMUTimer *poll;
    int key;
    int64_t deadline;
    unsigned pending,channel,mode;
    int dir;
} plug9;
static uint32_t cp_inputs9(unsigned bank)
{
    switch(bank){
    case 7:return 15u<<17;
    case 11:return 1u<<20;
    /* CP 4414a4, 4417ee/441860: BK4 f90809..c maps active low
     * AEL and AF-ON to 17.7/6. Electrically separate from AP 17.6. */
    /* 44166e / 4416da read half and full shutter as active low.
     * Unpressed contacts must not assert on the first scan. */
    /* a1ba36..a1baee reads BK4 f90aa4/5 = 17.21. a1bc1e inverts it.
     * Open mount with no electrical lens contacts. No lens response. */
    case 17:return (3u<<6)|(15u<<9)|(3u<<13)|(1u<<18)|(1u<<21);
    default:return 0;
    }
}
static uint32_t cp_level9(unsigned bank,uint32_t mask)
{
    if(bank==17 && plug9.key=='x')mask&=~(1u<<18);
    return mask;
}
static void cp_poll9(void *o)
{
    int64_t ns=now9();
    if(ns>=plug9.deadline){
        if(plug9.pending){
            enc9[plug9.channel]+=plug9.dir;
            plug9.pending--;
            plug9.deadline=ns+2000000;
        }else if(plug9.key){
            fprintf(stderr,"R5CP9 CONTACT up=%c host_us=%"PRId64" time=%"PRId64"\n",
                    plug9.key,g_get_monotonic_time(),ns);
            plug9.key=0;
            plug9.deadline=ns+70000000;
        }else{
            clearerr(plug9.file);
            int ch=fgetc(plug9.file);
            if(fg9_edge(ch,ns))plug9.deadline=ns+70000000;
            if(ch=='1' || ch=='5'){
                /* Maintained detent of the upper exposure selector.
                 * Only move the contact. The ADC driver samples it. */
                plug9.mode=ch-'0';
                fprintf(stderr,"R5CP9 DIAL contact=%u host_us=%"PRId64" time=%"PRId64"\n",
                        plug9.mode,g_get_monotonic_time(),ns);
                plug9.deadline=ns+50000000;
            }
            if(ch=='x' || ch=='m' || ch=='p' || ch=='+' || ch=='-' || ch=='>' || ch=='<'){
                plug9.key=ch;
                fprintf(stderr,"R5CP9 CONTACT down=%c host_us=%"PRId64" time=%"PRId64"\n",
                        ch,g_get_monotonic_time(),ns);
                if(ch=='x')plug9.deadline=ns+110000000;
                else if(ch=='m' || ch=='p')plug9.deadline=ns+110000000;
                else {
                    plug9.channel=ch=='>' || ch=='<';
                    plug9.dir=ch=='>' || ch=='+'?1:-1;
                    plug9.pending=plug9.channel?4:1;
                }
            }
        }
    }
    timer_mod(plug9.poll,ns+(plug9.pending?2000000:10000000));
}
static void cp_plug9(void)
{
    plug9.file=fopen("contacts.in","rb");
    if(!plug9.file){error_report("R5CP9 no contact strip");exit(2);}
    plug9.poll=timer_new_ns(QEMU_CLOCK_VIRTUAL,cp_poll9,NULL);
    timer_mod(plug9.poll,now9()+10000000);
}
