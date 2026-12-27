/* SPDX-License-Identifier: GPL-2.0-only
 * Immutable light source, separate from all AP/CP memory and scanout.
 * CP test input is a 1728-by-904 monochrome irradiance raster, linear
 * 12-bit LE. It enters at the same point as the diagnostic test chart.
 */
static uint16_t *irradiance_c;
#ifndef R5_RASTER_TEST
#include "sensor-response.h"
/* A serial transfer can complete just after VD. Capture the programmed
 * main-gate registers on an active readout. The next VD starts seeing
 * that integration. Transfers in skipped readouts are not new gates.
 * Drive latency and 8 ms optical units remain hypotheses. */
static struct {
    ImxGateC staged,current;
    unsigned origin,pan,lux,count,frame,still;
    bool stationary;
    struct {unsigned offset,level;} steps[16];
} imx_c;
static void optics_vd_c(unsigned frame)
{
    imx_c.current=imx_c.staged;
    imx_c.frame=frame;
    unsigned age=imx_c.origin && frame>=imx_c.origin?frame-imx_c.origin:0;
    unsigned phase=imx_c.still?(age>imx_c.still?(age-imx_c.still)&63:0):frame&63;
    imx_c.pan=imx_c.stationary?0:(phase<=32?phase:64-phase)*5;
    imx_c.lux=4096;
    for(unsigned i=0;i<imx_c.count;i++){
        if(imx_c.steps[i].offset>age)break;
        imx_c.lux=imx_c.steps[i].level;
    }
}
static void optics_input_c(unsigned frame,unsigned h,unsigned v)
{
    if(!imx_c.origin)imx_c.origin=frame;
    ImagerB *s=camera_bus_c;
    ImxGateC *g=&imx_c.current;
    if(!s || imx_c.frame!=frame){
        imx_c.current.valid=imx_c.staged.valid=false;
        fprintf(stderr,"R5CP9 SENSOR invalid input frame=%u vd=%u\n",frame,imx_c.frame);
        return;
    }
    bool accepted=imx_gate_c(&imx_c.staged,s->sensor,s->programmed,s->transfers,frame,h,v);
    fprintf(stderr,"R5CP9 GATE frame=%u tx=%u ok=%u H=%u V=%u shr=%u svr=%u spl=%u agd=%u conv=%x lines=%u ns=%u q16=%u time=%"PRId64" host_us=%"PRId64"\n",
            frame,s->transfers,accepted,h,v,imx_c.staged.shutter,imx_c.staged.svr,
            imx_c.staged.spl,imx_c.staged.gain,s->sensor[0x2d],imx_c.staged.lines,
            imx_c.staged.exposure_ns,imx_c.staged.response_q16,now9(),g_get_monotonic_time());
    fprintf(stderr,"R5CP9 ADC frame=%u tx=%u staged=%u valid=%u lines=%u ns=%u agd=%u q16=%u lux_q12=%u pan=%u time=%"PRId64" host_us=%"PRId64"\n",
            frame,g->tx,g->frame,g->valid,g->lines,g->exposure_ns,g->gain,g->response_q16,
            imx_c.lux,imx_c.pan,now9(),g_get_monotonic_time());
}
#endif
static inline uint16_t light_c(unsigned x,unsigned y,unsigned frame,unsigned width,unsigned height)
{
#ifdef R5_RASTER_TEST
    unsigned phase=frame&63;
    unsigned pan=(phase<=32?phase:64-phase)*5;
#else
    unsigned pan=imx_c.pan;
#endif
    /* All consumers see the same angular aperture at this instant. */
    unsigned col=(x<width?x:width-1)*1568/width;
    unsigned row=(y<height?y:height-1)*904/height;
    unsigned incident=irradiance_c?irradiance_c[row*1728+col+pan]:sample_b(x,y,frame);
#ifdef R5_RASTER_TEST
    return incident;
#else
    return imx_adc_c((incident*imx_c.lux+2048)>>12,&imx_c.current);
#endif
}
#ifndef R5_RASTER_TEST
static void optics_init_c(void)
{
    imx_c.stationary=g_getenv("R5C_STATIONARY")!=NULL;
    const char *delay=g_getenv("R5C_MOTION_AFTER");
    if(delay){
        char more;
        if(sscanf(delay,"%u%c",&imx_c.still,&more)!=1 || imx_c.still>65535)exit(1);
        fprintf(stderr,"R5CP9 optics still_vd=%u\n",imx_c.still);
    }
    const char *plan=g_getenv("R5C_LIGHT_STEPS");
    if(plan){
        gchar **items=g_strsplit(plan,",",-1);
        for(unsigned i=0;items[i];i++){
            unsigned when,level;
            char extra;
            if(i>=16 || sscanf(items[i],"%u=%u%c",&when,&level,&extra)!=2 ||
               (i?when<=imx_c.steps[i-1].offset:when!=0) || when>65535 || level>16384){
                fprintf(stderr,"R5CP9 invalid illumination profile\n");exit(1);
            }
            imx_c.steps[i].offset=when;
            imx_c.steps[i].level=level;
            imx_c.count++;
        }
        g_strfreev(items);
        if(!imx_c.count)exit(1);
    }
    fprintf(stderr,"R5CP9 optics stationary=%u shutter=P2S profile=%s\n",
            imx_c.stationary,plan?plan:"0=4096");
    const char *f=g_getenv("R5C_IRRADIANCE");
    if(!f){fprintf(stderr,"R5CP9 optical source=chart\n");return;}
    size_t n=1728*904;
    FILE *fp=fopen(f,"rb");
    uint16_t *data=g_new(uint16_t,n);
    if(!fp || fread(data,sizeof(*data),n,fp)!=n || fgetc(fp)!=EOF || ferror(fp)){
        fprintf(stderr,"R5CP9 optical input unavailable or wrong extent\n");
        exit(1);
    }
    fclose(fp);
    for(size_t i=0;i<n;i++){
        data[i]=GUINT16_FROM_LE(data[i]);
        if(data[i]>4095){fprintf(stderr,"R5CP9 optical input out of range\n");exit(1);}
    }
    irradiance_c=data;
    fprintf(stderr,"R5CP9 optical source=linear12 width=1728 height=904\n");
}
#endif
