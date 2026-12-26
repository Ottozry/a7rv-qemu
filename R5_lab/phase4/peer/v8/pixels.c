/* CPU implementation of the virtual still sensor, no proprietary firmware.
 * Native scene samples -> exposed RGGB12/14 -> bilinear RGB -> display transfer.
 * This follows the live sensor's kernel at the still image sampling pitch. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static const uint8_t patches[24][3]={
    {111,66,51},{191,133,102},{96,129,174},{68,106,56},{130,127,183},{76,178,163},
    {235,126,42},{74,81,177},{210,70,83},{89,53,106},{160,192,59},{230,159,36},
    {43,70,159},{62,147,75},{187,40,55},{244,209,52},{189,81,145},{16,148,182},
    {238,238,238},{192,192,192},{151,151,151},{115,115,115},{77,77,77},{44,44,44}};

static int pick(int c,int r,int g,int b){return c==0?r:c==1?g:b;}
static int patch(double px,double py,int c,double sn,double cs,int offset){
    int x=(int)px,y=(int)py;
    if(y>=106&&y<327&&x>=67&&x<371){
        if(x>=77&&x<365&&y>=116&&y<320&&(x-77)%48<44&&(y-116)%51<47)
            return patches[(x-77)/48+(y-116)/51*6][c];
        return pick(c,25,27,30);
    }
    if(x>=64&&x<576){
        if(y>=350&&y<372)return (x-64)/2;
        if(y>=373&&y<379&&x%32==0)return 200;
        if(y>=389&&y<392)return x>=offset&&x<offset+16?pick(c,245,157,46):pick(c,29,33,38);
    }
    if(x>=386&&x<578&&y>=299&&y<327){
        double u=px-386.5;
        return sin(.011*u*u+.16*u)>0?220:30;
    }
    if(x>=66&&x<578&&(x-66)%32<24&&y>=89&&y<92)return pick(c,142,154,165);
    double i=px-482.5,j=py-195.5,d=i*i+j*j;
    if(d<=85*85){
        double a=i*cs+j*sn,b=j*cs-i*sn;
        if(d>70*70&&d<76*76&&((x-482)%20==0||(y-195)%20==0))return pick(c,76,85,90);
        if(a>7&&fabs(b)<4)return pick(c,248,135,38);
        if(d>80*80||d<7*7)return pick(c,24,26,30);
        if(d<70*70&&((a>0)^(b>0)))return pick(c,33,39,46);
        return pick(c,232,232,227);
    }
    return 66+y*30/480+((x%32==0||y%32==0)?10:0)+pick(c,-7,0,4);
}

int sample8(unsigned w,unsigned h,unsigned frame,unsigned crop,unsigned pw,unsigned ph,
            unsigned levels,const uint8_t *src,const uint16_t *gain,const uint8_t *tone,
            uint16_t *cfa,uint8_t *dst){
    if(w<4||h<4||w>9504||h>6336||((w|h)&1)||!cfa||!dst||!gain||!tone)return -1;
    if(levels!=4096&&levels!=16384)return -2;
    for(int i=0;i<256;i++)if(gain[i]>=levels)return -2;
    if(src){
        for(unsigned y=0;y<h;y++)for(unsigned x=0;x<w;x++){
            unsigned k=y*w+x;
            cfa[k]=gain[src[3*k+(x&1)+(y&1)]];
        }
    }else{
        double scale=crop?2./3.:1.;
        double dx=pw*scale/w,dy=ph*scale/h;
        double t=frame*(2.*3.141592653589793/125.),sn=sin(t),cs=cos(t);
        int n=(frame*5)%992,offset=64+(n>496?992-n:n);
        for(unsigned y=0;y<h;y++){
            double py=240.+(y+.5-h*.5)*dy;
            for(unsigned x=0;x<w;x++){
                double px=320.+(x+.5-w*.5)*dx;
                cfa[y*w+x]=gain[patch(px,py,(x&1)+(y&1),sn,cs,offset)];
            }
        }
    }
    int pitch=(int)w;
    for(unsigned y=1;y<h-1;y++){
        uint8_t *row=dst+y*w*3;
        for(unsigned x=1;x<w-1;x++){
            const uint16_t *v=cfa+y*w+x;
            unsigned r,g,b;
            if((x^y)&1){
                unsigned a=(v[-1]+v[1]+1)/2,d=(v[-pitch]+v[pitch]+1)/2;
                g=v[0];r=(y&1)?d:a;b=(y&1)?a:d;
            }else{
                unsigned other=(v[-pitch-1]+v[-pitch+1]+v[pitch-1]+v[pitch+1]+2)/4;
                g=(v[-1]+v[1]+v[-pitch]+v[pitch]+2)/4;
                r=(y&1)?other:v[0];b=(y&1)?v[0]:other;
            }
            row[3*x]=tone[r];row[3*x+1]=tone[g];row[3*x+2]=tone[b];
        }
        memcpy(row,row+3,3);
        memcpy(row+3*w-3,row+3*w-6,3);
    }
    memcpy(dst,dst+w*3,w*3);
    memcpy(dst+(h-1)*w*3,dst+(h-2)*w*3,w*3);
    return 0;
}

