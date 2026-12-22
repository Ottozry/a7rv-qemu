/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated settings for a display transmitter without a connected cable.
 * A request changes the transmitter configuration only, never its link state.
 */
#define ADF_QUEUE 0x92840747u
#define HDMI_QUEUE 0x909a015au
#define PORT_QUEUE 0x909c015bu
#define LEVEL_QUEUE 0x912f0335u
struct monitor {
    u32 format_set,format,premium_set,premium,cable,route,device;
    u32 output_count,mask,output[4],layout[8],brightness[2];
    u8 page147[576],switch429,switch500;
    u32 port,hdmi109,gamma;
    u32 level,hdmi127,sound_queries;
    u32 settings[5],extra[4],sound[8],out_mode;
    u32 msg150[3],beep_option,hdmi10a,hdmi101[2],hdmi117[2];
    u32 path,signals[2],level_enabled,panel119;
#ifdef R5_IMAGER
    u8 switch146;
#endif
};
static struct monitor monitor;
static int display_request(struct monitor *m,struct response *r,u32 task,
                           u32 dest,u32 src,const u8 *p,u32 len){
    if(dest!=ADF_QUEUE && dest!=HDMI_QUEUE && dest!=PORT_QUEUE && dest!=LEVEL_QUEUE)return 0;
    if(!task || len<8 || (src&0xfffff000u)!=0x81cf6000u)return 0;
    const u32 word=get32(p),meta=get32(p+4);
    r->op=word>>16;
#ifdef R5_IMAGER
    /* appFw.so 3522a2c..3522a9c. The sender explicitly limits this
       two-byte payload to 0 and 1 and consumes the reply status at +8. */
    if(dest==ADF_QUEUE && word==0x0146200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9])return -71;
        m->switch146=p[8];
        r->w[0]=0x1146200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
#endif
    if(dest==ADF_QUEUE && word==0x0119200du){
        if(len!=28||meta!=0x8001001cu||p[8]>1||p[9]>1||p[10]>1)return -70;
        m->panel119=get32(p+8)&0xffffffu;
        r->w[0]=0x1119200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==LEVEL_QUEUE && (word==3 || word==4)){
        if(len!=24)return -65;
        for(u32 i=4;i<24;i++)if(p[i])return -66;
        r->op=word;m->level_enabled=word==3;
        /* Setup only, no fabricated IMU samples. */
        r->w[0]=word;
        for(u32 i=1;i<6;i++)r->w[i]=0;
        r->n=24;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0328200du){
        if(len!=10||meta!=0x8001000au||p[9])return -67;
        m->path=p[8];
        r->w[0]=0x1328200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0329200du){
        if(len!=16||meta!=0x80010010u||p[8]!=1)return -68;
        m->signals[0]=get32(p+8);m->signals[1]=get32(p+12);
        /* 352a5a8 consumes +8 on a scoped qid. 352aaa0 handles code
           1329 on the permanent qid. Both go to the supplied source. */
        r->w[0]=0x1329200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01172500u){
        /* Two selector/value pairs at 352b4a4..352b4cc. The reply layout
           comes from the R5 template at 352b444. */
        if(len!=12||meta!=0x1000cu)return -64;
        m->hdmi117[0]=p[8]|p[9]<<8;m->hdmi117[1]=p[10]|p[11]<<8;
        r->w[0]=0x81172500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01012500u){
        if(len!=16||meta!=0x10010u)return -63;
        m->hdmi101[0]=get32(p+8);m->hdmi101[1]=get32(p+12);
        /* Accept transmitter setup with no receiver connected. */
        r->w[0]=0x81012500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x010a2500u){
        if(len!=12||meta!=0x1000cu||p[8]>1)return -59;
        m->hdmi10a=p[8];
        r->w[0]=0x810a2500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0325200du){
        /* Status and 16 capability bytes. No optional audio/display
           endpoints are attached to this profile (3523fd0, 3524020). */
        if(len!=8||meta!=0x80010008u)return -60;
        r->w[0]=0x1325200du;r->w[1]=0x1001cu;
        for(u32 i=2;i<7;i++)r->w[i]=0;
        r->n=28;return 1;
    }
    if(dest==ADF_QUEUE && word==0x032a200du){
        if(len!=10||meta!=0x8001000au)return -61;
        m->beep_option=p[8]|p[9]<<8;
        r->w[0]=0x132a200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0150200du){
        if(len!=20||meta!=0x80010014u)return -62;
        for(u32 i=0;i<3;i++)m->msg150[i]=get32(p+8+i*4);
        r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0142200du||word==0x015a200du||word==0x0145200du||
       word==0x011b200du||word==0x0160200du||word==0x0165200du||word==0x0327200du)){
        if(meta!=(0x80010000u|len))return -54;
        if(r->op==0x327){
            if(len!=40)return -55;
            for(u32 i=0;i<8;i++)m->sound[i]=get32(p+8+i*4);
        }else if(r->op==0x165){
            if(len!=10||p[8]!=2||p[9])return -56;
            m->out_mode=p[8];
        }else{
            if(r->op==0x145){
                if(len!=24)return -57;
                for(u32 i=0;i<4;i++)m->extra[i]=get32(p+8+i*4);
            }else{
                if(len!=10)return -58;
                u32 idx=r->op==0x142?0:r->op==0x15a?1:r->op==0x11b?2:3;
                m->settings[idx]=p[8]|p[9]<<8;
            }
            r->n=0;return 1;
        }
        r->w[0]=word|0x10000000u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && word==0x032e200du){
        if(len!=10||meta!=0x8001000au||p[8]>16||p[9])return -46;
        m->level=p[8];
        r->w[0]=0x132e200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01272500u){
        if(len!=12||meta!=0x1000cu)return -47;
        m->hdmi127=get32(p+8);r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && word==0x033d200du){
        /* 35255a4 expects 24 bytes, status at +8 and a u64 at +16.
           No separate system sound resource mapped in the virtual board. */
        if(len!=8||meta!=0x80010008u)return -48;
        m->sound_queries++;
        r->w[0]=0x133d200du;r->w[1]=0x10018u;
        r->w[2]=r->w[3]=r->w[4]=r->w[5]=0;r->n=24;return 1;
    }
    if(dest==PORT_QUEUE && word==0x01010000u){
        if(len!=12||meta!=0x1000cu||get32(p+8)>1)return -42;
        m->port=get32(p+8);
        /* The receiver explicitly compares the echoed bit at 3527e98. */
        r->w[0]=0x81010000u;r->w[1]=0x10010u;r->w[2]=0;r->w[3]=m->port;
        r->n=16;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01092500u){
        if(len!=12||meta!=0x1000cu||get32(p+8)>1)return -43;
        m->hdmi109=get32(p+8);
        r->w[0]=0x81092500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0161200du){
        if(len!=10||meta!=0x8001000au||p[8]>4||p[9])return -44;
        m->gamma=p[8];
        r->w[0]=0x1161200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0429200du||word==0x0500200du)){
        if(len!=10||meta!=0x8001000au||p[9]||p[8]>1)return -40;
        if(r->op==0x429)m->switch429=p[8];else m->switch500=p[8];
        r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0147200du){
        /* R5 3523178: 584 in, 12 out. Hold only the configuration,
           without attempting to transform camera image data. */
        if(len!=584||meta!=0x80010248u||p[8]!=1||p[10]||p[11]!=2)return -41;
        for(u32 i=0;i<sizeof(m->page147);i++)m->page147[i]=p[8+i];
        r->w[0]=0x1147200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0118200du || word==0x011a200du ||
                          word==0x014c200du || word==0x0159200du)){
        if(meta!=(0x80010000u|len))return -35;
        if(r->op==0x118){
            if(len!=22)return -36;
            /* Send-only with asynchronous notification. The actual R5
               dispatcher at 352a994 handles class 200d code 1118, consumes
               status at byte 8, and generates R5 event d2 on its own. */
            for(u32 i=0;i<3;i++)m->output[i]=get32(p+8+4*i);
            m->output[3]=p[20]|p[21]<<8;
            m->output_count++;
        }else if(r->op==0x11a){
            if(len!=14)return -37;
            m->brightness[0]=get32(p+8);m->brightness[1]=p[12]|p[13]<<8;
        }else if(r->op==0x14c){
            if(len!=40)return -38;
            for(u32 i=0;i<8;i++)m->layout[i]=get32(p+8+4*i);
        }else{
            if(len!=10 || (p[8]&16) || p[9])return -39;
            m->mask=p[8];
            r->n=0;return 1;
        }
        r->w[0]=word|0x10000000u;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && word==0x016a200du){
        if(len!=8||meta!=0x80010008u)return -33;
        /* R5 appFw 3523d0c copies exactly 18 bytes. The nominal dimensions
           are inferred from Sony RGB dot counts, not a panel trace. */
        r->w[0]=0x116a200du;r->w[1]=0x00010012u;
        r->w[2]=1024u|(682u<<16);
        r->w[3]=2048u|(1536u<<16);
        r->w[4]=3u|(1u<<8);
        r->n=18;
        return 1;
    }else if(dest==ADF_QUEUE && word==0x013d200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9]>2)return -34;
        m->route=p[9];m->device=p[8];
        r->w[0]=0x113d200du;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
        return 1;
    }else if(dest==ADF_QUEUE && word==0x032d200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9])return -31;
        m->format=p[8];m->format_set=1;
    }else if(dest==HDMI_QUEUE && word==0x01022500u){
        if(len!=12||meta!=0x0001000cu||p[8]>1||p[9]||p[10]||p[11])return -32;
        m->premium=p[8];m->premium_set=1;
    }else return 0;
    /* The AP uses only the 32-bit result at +8. The virtual completion
       header follows the request family; no claim of a physical CP trace. */
    r->w[0]=word|0x80000000u;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
    return 1;
}
