/* SPDX-License-Identifier: GPL-2.0-only
 * Read exactly one known volatile UI parameter and model a fixed full-frame
 * lens. No state writes to the backup service. Input keys and pixels play no
 * role in selecting the notification. */
#define AREA_SETTING 0x02cf027du
struct area_service {int width;uint32_t value;int last,wanted;};
#define AREA_INITIAL {0,~0u,-1,-1}

static int area_observe(struct area_service *m,int width,uint32_t val){
#ifdef R5_FULL
    /* One byte in ILCE-7RM5 v4.00. 0=ON, 1=AUTO, 2=OFF.
       When the APS-C menu rolls back a selection, follow the committed
       value. A failed query must never turn a previously active crop off. */
    if(width!=1||val>2)return 0;
    if(m->value!=val||m->width!=width){
        m->width=width;
        m->value=val;
    }
#else
    if(m->value!=val||m->width!=width){
        printf("R5_AREA_READ reg=%x width=%d value=%x\n",AREA_SETTING,width,val);
        m->width=width;m->value=val;
    }
    if((width!=1&&width!=2&&width!=4)||val>2)return 0;
#endif
    m->wanted=val==0?1:0;
    return m->last!=m->wanted;
}
static void area_encode(const struct area_service *m,uint32_t w[3]){
    w[0]=0x20540001u;w[1]=0;w[2]=(uint32_t)m->wanted;
}
static void area_finish(struct area_service *m,int rc){
    if(!rc)m->last=m->wanted;
}
