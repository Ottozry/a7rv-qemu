/* Own virtual board wiring for Sony input.ko. All codes are taken from the
 * two input tables in CX89200_UC2.bin. The driver reads this wiring once
 * at boot. Use only on a disposable Backup_load=1 Backup_save=0 guest.
 * No file replacement, application injection, or persistent writes. */
#ifndef R5_BOARDKEYS_H
#define R5_BOARDKEYS_H
#ifdef R5_DIAL
#include "dial.h"
#endif
static int wire_keys(int (*fetch)(uint32_t,void*,int),
                     int (*store)(uint32_t,uint32_t,const void*)){
    static uint32_t v[4096],checkdata[4096];
    const uint32_t id=0x01120000;
    const uint32_t codes[]={0x1ac,3,0x15,0x30,0x1af,0x1ab,0x1f7,
#ifdef R5_SCREEN
        0x1f8,0x7095,
#endif
    };
    enum { button_count=sizeof codes/sizeof codes[0],
#ifdef R5_DIAL
           /* Five native ADC keys, eight detents, one original GPIO
              and four extra buttons. Omit the virtual board's absent stick. */
           key_count=5+r5_dial_count+1+4-12
#else
           key_count=button_count
#endif
    };
    char link[48]={0};
    if(!R5_VOLATILE_BACKUP() || readlink("/dev/nflasha1",link,47)!=10 ||
       strcmp(link,"/dev/loop0") ||
       has("/proc/modules","input "))return 11;
    int n=fetch(id,v,sizeof v);
    printf("R5_KEY_TABLE n=%d header=%x,%x,%x,%x sets=%u size=%u\n",
              n,v[0],v[1],v[2],v[3],v[4],v[5]);
    if(n<792||n>(int)sizeof v || v[0]!=0x214e4942 || v[1]!=0x348||
       v[2]!=1||v[3]!=0x348||v[4]!=1||v[5]!=0x300)return 12;
    const uint32_t *templ=v+6+16*11;
    if(templ[1]!=2||templ[2]!=17||templ[3]!=18||templ[4]!=1||templ[9]!=0x66)return 13;
    /* input.ko indexes contiguous groups by electrical source. The screen
       profile leaves every stock record in place. */
    if(n!=4632)return 14;
    for(unsigned j=6+16*12;j<6+16*(12+key_count);j++)if(v[j])return 14;
#ifdef R5_DIAL
    /* Contacts drive the virtual converter. The actual GPIO key bank
       contains only the four buttons at the end of the key list. */
    uint32_t button[16];
    memcpy(button,templ,64);
    for(unsigned j=0;j<5;j++)if(v[6+j*16+1]!=1||v[6+j*16+2]!=0)return 17;
    const uint32_t low[]={0,256,768,0,92,274,440,440};
    const uint32_t high[]={255,767,1023,91,273,439,599,599};
    for(unsigned i=0;i<r5_dial_count;i++){
        uint32_t *row=v+6+16*(i+5);
        const struct r5_contact *d=r5_dials+i;
        memcpy(row,v+6,64);
        row[2]=i<3?11:i<7?16:17;
        row[5]=low[i];
        row[6]=high[i];
        row[8]=4;
        row[9]=d->code;
        row[10]=d->position;
        row[11]=d->group;
    }
    memcpy(v+6+16*(5+r5_dial_count),button,64);
    for(unsigned i=5;i<button_count;i++){
        uint32_t *row=v+6+16*(i+1+r5_dial_count);
        memcpy(row,button,64);
        row[3]=i+1;row[4]=0;row[9]=codes[i];
    }
    puts("R5_BOARD_DIAL adc=11,16,17 codes=71c9,71ca latched=1 save=0");
#else
    for(unsigned i=0;i<button_count;i++){
        uint32_t *row=v+6+16*(i+12);
        memcpy(row,templ,64);
        row[3]=i+1; /* GPIO17 virtual buttons, idle low. */
        row[4]=0;
        row[9]=codes[i];
    }
#endif
    v[1]+=key_count*64;v[3]+=key_count*64;v[5]+=key_count*64;
    int rc=store(0x112,id,v);
    if(rc<0){printf("R5_WIRE_ERROR rc=%d\n",rc);return 15;}
    if(fetch(id,checkdata,sizeof checkdata)!=n||memcmp(v,checkdata,n))return 16;
#ifdef R5_DIAL
    puts("R5_VIRTUAL_GPIO port=17 dpad=adc0 menu=6 play=7 delete=8 fn=9 save=0");
#else
    puts("R5_VIRTUAL_GPIO port=17 enter=1 up=2 left=3 down=4 right=5 menu=6 play=7"
#ifdef R5_SCREEN
         " delete=8 fn=9"
#endif
         " save=0");
#endif
    return 0;
}
#endif
