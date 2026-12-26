/* SPDX-License-Identifier: GPL-2.0-only
 * Functional color sensor. In-memory source -> RGGB12 -> WB/demosaic ->
 * display transfer function -> CP measurement layer -> LIRO overlay.
 * A lab model, not an emulation of Sony's sensor silicon or image tuning. */
#include <zlib.h>
static struct {
    uint8_t chart[LC_BYTES],rgb[LC_BYTES],tone[4096];
    uint16_t cfa[LC_PIXELS],linear[256],scale[256];
    unsigned started,revision,rate;
    double phase;
} sensor;
static void paint_patch(int x,int y,int w,int h,int r,int g,int b)
{
    for(int j=y;j<y+h;j++)
        for(int i=x;i<x+w;i++){
            uint8_t *c=&sensor.chart[(j*640+i)*3];
            c[0]=r;c[1]=g;c[2]=b;
        }
}
static void calibration_target(void)
{
    /* Luminance steps, neutral ramp, color patches, slanted edges,
     * line-pair wedges and a moving radial shutter reference. */
    static const uint8_t patches[][3]={
        {111,66,51},{191,133,102},{96,129,174},{68,106,56},{130,127,183},{76,178,163},
        {235,126,42},{74,81,177},{210,70,83},{89,53,106},{160,192,59},{230,159,36},
        {43,70,159},{62,147,75},{187,40,55},{244,209,52},{189,81,145},{16,148,182},
        {238,238,238},{192,192,192},{151,151,151},{115,115,115},{77,77,77},{44,44,44}};
    for(unsigned i=0;i<256;i++){
        double v=i/255.;
        sensor.linear[i]=(uint16_t)lrint(4095.*(v<0.04045?v/12.92:pow((v+0.055)/1.055,2.4)));
    }
    for(unsigned i=0;i<4096;i++){
        double v=i/4095.;
        sensor.tone[i]=(uint8_t)lrint(255.*(v<=.0031308?12.92*v:1.055*pow(v,1./2.4)-.055));
    }
    for(int y=0;y<480;y++)for(int x=0;x<640;x++){
        int g=66+(y*30/480)+((x%32==0||y%32==0)?10:0);
        paint_patch(x,y,1,1,g-7,g,g+4);
    }
    paint_patch(67,106,304,221,25,27,30);
    for(int i=0;i<24;i++){
        const uint8_t *p=patches[i];
        paint_patch(77+i%6*48,116+i/6*51,44,47,p[0],p[1],p[2]);
    }
    for(int x=0;x<512;x++){
        int g=x/2;
        paint_patch(64+x,350,1,22,g,g,g);
        if(x%32==0)paint_patch(64+x,373,1,6,200,200,200);
    }
    for(int x=0;x<192;x++){
        int g=sin(.011*x*x+.16*x)>0?220:30;
        paint_patch(386+x,299,1,28,g,g,g);
    }
    for(int k=0;k<16;k++)
        paint_patch(66+k*32,89,24,3,142,154,165);
    sensor.started=1;
}
/* The active still aperture is 3:2. Center crops keep the pixel pitch.
 * 0..3 are the stock aspect enum. 4..7 are used only when the matching
 * community application actually sends its extended 402d selection. */
static void active_area(int *width,int *height)
{
    static const uint16_t size[][2]={
        {640,426},{568,426},{640,360},{426,426},
        {640,396},{640,268},{532,426},{640,346}
    };
    unsigned index=lv.medium==1&&lv.aspect<8?lv.aspect:2;
    *width=size[index][0];*height=size[index][1];
}
/* Reflective, center-weighted metering over the active picture, before
 * exposure, clipping and overlay. The internal chart has a calibrated
 * incident level. Local sources are normalized to 18% linear gray.
 * One correction per ~320 ms at most, with a Schmitt band, so video
 * flicker cannot fill the firmware's CP notification queue. */
static void meter_scene(struct r5_peer *p)
{
    if(!lv.gate||!lv.visible||!lv.valid||lv.source==4)return;
    if(!lv.source){
        if(lv.scene_ev!=0.){lv.scene_ev=0.;lv.dirty=1;}
        lv.meter_stamp=0;
        return;
    }
    unsigned fov=(lv.crop||lv.native_crop?1u:0u)|(lv.medium<<1)|(lv.aspect<<3)|(lv.ae<<6);
    int changed=!lv.meter_stamp||lv.meter_epoch!=lv.epoch||lv.meter_fov!=fov;
    if(!changed&&(lv.rx==lv.meter_stamp||lv.cycles-lv.meter_cycle<4))return;
    if(!sensor.started)calibration_target();
    int w,h,mul=(fov&1)?2:3;
    active_area(&w,&h);
    double total=0,weights=0;
    for(int j=0;j<40;j++)for(int i=0;i<64;i++){
        int y=240+(2*j-39)*h*mul/240,x=320+(2*i-63)*w*mul/384;
        int dc=(i-32)*(i-32)+2*(j-20)*(j-20);
        const uint8_t *v=lv.raw+3*(y*640+x);
        double light=.2126*sensor.linear[v[0]]+.7152*sensor.linear[v[1]]+.0722*sensor.linear[v[2]];
        /* Approximate patterns for the AP's five metering choices. */
        double weight;
        switch(lv.mode==1?0:lv.ae){
        case 1:weight=dc<150?7.:dc<490?2.:1.;break;
        case 2:weight=dc<24?1.:0.;break;
        case 3:weight=1.;break;
        case 4:weight=1.+light*light/65536.;break;
        default:weight=dc<490?2.:1.;break;
        }
        total+=weight*light;
        weights+=weight;
    }
    double input=log2(fmax(1./256.,total/(4095.*weights*.18)));
    lv.meter_iir=changed?input:.7*lv.meter_iir+.3*input;
    lv.meter_stamp=lv.rx;lv.meter_epoch=lv.epoch;
    lv.meter_fov=fov;lv.meter_cycle=lv.cycles;
    if(!changed&&(cp.frames-lv.meter_frame<8||fabs(lv.meter_iir-lv.scene_ev)<.25))return;
    lv.meter_frame=cp.frames;
#ifdef R5_NATIVE_AE
    double target=lv.meter_iir;
#else
    double target=round(lv.meter_iir*3.)/3.;
#endif
    if(!changed)target=fmax(lv.scene_ev-1.,fmin(target,lv.scene_ev+1.));
    if(target!=lv.scene_ev){lv.scene_ev=target;lv.dirty=1;}
    if(++lv.meter_events<=40)fprintf(p->log,"IM_METER n=%u epoch=%u fov=%u ev3=%d source=%u\n",
          lv.meter_events,lv.epoch,fov,(int)lrint(lv.scene_ev*3.),lv.source);
}
static void chart_motion(unsigned frame)
{
    double theta=frame*(2.0*3.141592653589793/125.);
    double sn=sin(theta),cs=cos(theta);
    for(int j=-85;j<=85;j++)for(int i=-85;i<=85;i++){
        int d=i*i+j*j;
        if(d>85*85)continue;
        double x=i*cs+j*sn,y=j*cs-i*sn;
        int r=232,g=232,b=227;
        if(d>80*80 || d<7*7){r=24;g=26;b=30;}
        else if(d<70*70 && ((x>0)^(y>0))){r=33;g=39;b=46;}
        if(x>7 && fabs(y)<4){r=248;g=135;b=38;}
        if(d>70*70&&d<76*76&&(i%20==0||j%20==0)){r=76;g=85;b=90;}
        paint_patch(482+i,195+j,1,1,r,g,b);
    }
    int t=(frame*5)%992;
    paint_patch(64,389,512,3,29,33,38);
    paint_patch(64+(t>496?992-t:t),389,16,3,245,157,46);
}
static void sample_sensor(void)
{
    if(!sensor.started)calibration_target();
    if(!lv.source)chart_motion(cp.frames);
    if(sensor.revision!=cp.revision){
        double gain=exp2(lv.ev);
        for(unsigned i=0;i<256;i++)
            sensor.scale[i]=(uint16_t)fmin(4095.,sensor.linear[i]*gain+.5);
        sensor.revision=cp.revision;
    }
    const uint8_t *source=lv.source?lv.raw:sensor.chart;
    int w,h;
    active_area(&w,&h);
    int mul=(lv.crop||lv.native_crop)?2:3;
    /* Keep a one-pixel sample margin for the demosaic kernel. */
    for(int y=0;y<480;y++){
        int sy=(y-240)*mul/3+240;
        for(int x=0;x<640;x++){
            int sx=(x-320)*mul/3+320;
            unsigned c=(x&1)+(y&1);
            sensor.cfa[y*640+x]=sensor.scale[source[(sy*640+sx)*3+c]];
        }
    }
    memset(sensor.rgb,0,LC_BYTES);
    for(int y=(480-h)/2;y<(480+h)/2;y++){
        uint8_t *dst=sensor.rgb+y*640*3;
        int left=w==640?1:(640-w)/2;
        for(int x=left;x<640-left;x++){
            const uint16_t *v=&sensor.cfa[y*640+x];
            unsigned red,grn,blu;
            if((y^x)&1){
                grn=v[0];
                unsigned a=(v[-1]+v[1]+1)/2,b=(v[-640]+v[640]+1)/2;
                red=(y&1)?b:a;blu=(y&1)?a:b;
            }else{
                grn=(v[-1]+v[1]+v[-640]+v[640]+2)/4;
                unsigned other=(v[-641]+v[-639]+v[639]+v[641]+2)/4;
                red=(y&1)?other:v[0];blu=(y&1)?v[0]:other;
            }
            dst[3*x]=sensor.tone[red];
            dst[3*x+1]=sensor.tone[grn];
            dst[3*x+2]=sensor.tone[blu];
        }
        if(w==640){
            memcpy(dst,dst+3,3);
            memcpy(dst+639*3,dst+638*3,3);
        }
    }
}
static void alpha_pixel(uint8_t *p,unsigned r,unsigned g,unsigned b,unsigned a)
{
    unsigned bkg=255-a;
    p[0]=(r*a+p[0]*bkg+127)/255;
    p[1]=(g*a+p[1]*bkg+127)/255;
    p[2]=(b*a+p[2]*bkg+127)/255;
}
#ifdef R5_NATIVE_AE
static unsigned iso_auto_label(void){return native_ae.iso_auto;}
static unsigned r5_blit_widgets(void)
{
    unsigned pos=4,mask=0;
    if(!lv.mp||lv.gate==2)return 0;
    for(unsigned k=0;k<native_ae.commands;k++){
        struct r5_blit7 b;
        memcpy(&b,native_ae.bitmaps+pos,sizeof(b));
        pos+=sizeof(b);
        const uint8_t *data=native_ae.bitmaps+pos;
        pos+=b.bytes;
        unsigned bit=1u<<b.group;
        if(!(lv.mp&bit))continue;
        mask|=bit;
        for(int j=0;j<b.height;j++){
            int y=b.y+j;
            if((unsigned)y>=480)continue;
            for(int i=0;i<b.width;i++){
                int x=b.x+i;
                if((unsigned)x>=640)continue;
                uint16_t t;
                memcpy(&t,data+2*(j*b.pitch+i),2);
                if(t&15)alpha_pixel(sensor.rgb+3*(640*y+x),17*(t>>12),17*((t>>8)&15),
                                    17*((t>>4)&15),17*(t&15));
            }
        }
    }
    return mask;
}
#else
static void mp_label(char *text,unsigned xy)
{
    unsigned x=xy&65535,y=xy>>16;
    if(x>=640||y>=480)return;
    for(;*text && x<640;x+=(*text++=='.'?8:14)){
        const uint8_t *glyph=lv.mem+0x200000+((unsigned char)*text)*18*32;
        for(unsigned pass=0;pass<2;pass++)for(int j=0;j<32;j++)for(int i=0;i<18;i++){
            unsigned a=glyph[j*18+i],dx=x+i,dy=y+j;
            if(!a||dx>=639||dy>=479)continue;
            uint8_t *pixel=sensor.rgb+3*(dy*640+dx);
            if(pass)alpha_pixel(pixel,245,245,245,a);
            else{
                if(dx&&dy)alpha_pixel(pixel-1923,0,0,0,a);
                alpha_pixel(pixel+1923,0,0,0,a);
            }
        }
    }
}
static unsigned iso_auto_label(void)
{
    /* AP ISO MP state: byte 1 selects AUTO, byte 3 reveals the actual
     * sensitivity under half-press. Use only its own complete group. */
    return lv.packets && !lv.iso_select && !lv.iso_label &&
           (lv.iso_flags&0x01000100u)==0x100u;
}
#endif
static unsigned overlay_panel(void)
{
    for(unsigned i=0;i<LC_PIXELS;i++){
        uint16_t t=lv.plane[i];
        if(t&15)alpha_pixel(sensor.rgb+3*i,17*(t>>12),17*((t>>8)&15),
                            17*((t>>4)&15),17*(t&15));
    }
#ifdef R5_CARD
    if(lv.gate==4)return 0;
#endif
    if(!(lv.options&1))return 0;
#ifdef R5_NATIVE_AE
    return r5_blit_widgets();
#else
    /* Paint only the widgets requested in the current Sony panel message.
     * A focus border belongs to the AP, independent from MP text. */
    char text[28];
    if(lv.mp&4){
        snprintf(text,sizeof(text),"1/%u",cp.tv);
        mp_label(text,lv.coordinate[2]);
    }
    if(lv.mp&2){
        if(cp.av>=1000)snprintf(text,sizeof(text),"F%u",cp.av/100);
        else snprintf(text,sizeof(text),"F%u.%u",cp.av/100,(cp.av/10)%10);
        mp_label(text,lv.coordinate[1]);
    }
    if(lv.mp&1){
        if(iso_auto_label())snprintf(text,sizeof(text),"ISO AUTO");
        else snprintf(text,sizeof(text),"ISO%u",sensitivity[cp.iso-8]);
        mp_label(text,lv.coordinate[0]);
    }
    return lv.mp;
#endif
}
#ifdef R5_CARD
#include "shot.h"
#endif
static void sensor_frame(struct r5_peer *p)
{
#ifdef R5_CARD
    r5_shot_gate();
    if(lv.gate==4){
        if(!lv.mem||!lv.initialized||!lv.visible||!r5_replay(p))return;
    }else
#endif
    {
        if(!lv.mem||!lv.initialized||!lv.visible||!lv.valid||!lv.gate||lv.source==4)return;
        sample_sensor();
    }
    uint32_t crc=crc32(0,sensor.rgb,LC_BYTES);
#ifdef R5_CARD
    r5_expose(p,crc);
#endif
    unsigned mp=overlay_panel();
    uint32_t *h=(uint32_t *)lv.mem;
    unsigned k=++cp.frames;
    __atomic_store_n(h,2*k-1,__ATOMIC_SEQ_CST);
    h[1]=0x3652354f;h[2]=k;h[3]=lv.serial;h[4]=lv.mode;h[5]=mp;
    h[6]=cp.av;h[7]=cp.tv;h[8]=sensitivity[cp.iso-8];h[9]=(uint32_t)(lv.bias+15);
    h[10]=lv.epoch;h[11]=lv.source;h[12]=lv.crop||lv.native_crop;h[13]=lv.rx;
    h[14]=lv.medium;h[15]=lv.gate;h[16]=lv.turns;h[17]=cp.ack;h[18]=cp.fail;
    h[19]=lv.received;h[20]=p->presents;h[21]=lv.presented;
    h[22]=(lv.switched&65535)|(lv.aspect<<16)|(lv.ae<<20)|(iso_auto_label()<<24);h[23]=lv.params;
    h[24]=crc;h[25]=crc32(0,(uint8_t *)lv.plane,sizeof(lv.plane));
    h[26]=lv.coordinate[0];h[27]=lv.coordinate[1];h[28]=lv.coordinate[2];
    h[29]=cp.revision;h[30]=lv.iso_select|(lv.native_iso<<8);
    memcpy(lv.mem+0x10000,sensor.rgb,LC_BYTES);
    h[31]=crc32(0,sensor.rgb,LC_BYTES);
    __atomic_store_n(h,2*k,__ATOMIC_RELEASE);
    if(k<=3||k%125==0 || lv.consumed!=cp.revision){
        fprintf(p->log,"IM_FRAME n=%u serial=%u mp=%x source=%u crop=%u av=%u tv=%u iso=%u sensor=%x layer=%x rgb=%x\n",
           k,lv.serial,mp,lv.source,h[12],cp.av,cp.tv,h[8],crc,h[25],h[31]);
        lv.consumed=cp.revision;
    }
}
