/* SPDX-License-Identifier: GPL-2.0-only
 * Fixed configuration registers between AP and CameraBackground.
 * Sizes and return paths are specific to ILCE-7RM5 4.00. */
static struct {
    u32 barrier,format_ticket,phase,setting409d,state_request,state_sent,client;
    u32 release_id,release_serial,release_type,release_arg;
    u32 release_state[13];
    u8 pipe4073,format[16],area[16],table[320],selector,movie_format[12];
} pipeline8;
static int mode_completed8(struct response *r,const u8 *p,u32 head){
    r->op=head>>16;r->n=12;r->w[0]=(head&0xffff0000u)|1;
    r->w[1]=get32(p+4);r->w[2]=0xf000;
    return 1;
}
static int mode_register8(struct response *r,const u8 *p,u32 len,u32 head){
    switch(head){
    case 0x414d0005u: /* +355ba4c PID_GET_LENS_POS_INFO */
        if(len!=8)return -92;
        mode_completed8(r,p,head);
        /* Fixed prime, three stationary encoder positions at the origin.
           4.00 consumes u16 at 12, u32 at 16 and u16 at 20. */
        r->w[3]=r->w[4]=r->w[5]=0;
        r->n=24;
        return 1;
    case 0x30030000u: /* +35654cc, 16-byte reply, reserved word zero */
    case 0x30120000u: /* +35656a8 */
    case 0x302c0000u: /* +3565748 */
        if(len!=24||get32(p+8)||get32(p+12)||get32(p+16)||get32(p+20))return -74;
        pipeline8.barrier=get32(p+4);
        pipeline8.phase=head>>16;
        if(pipeline8.phase==0x3003){
            mode_completed8(r,p,head);
            r->w[3]=0;r->n=16;
            return 1;
        }
        break;
    case 0x40000005u: /* +33d10f8 -> +3565440 set_movie_format */
        if(len!=20)return -82;
        for(u32 i=0;i<12;i++)pipeline8.movie_format[i]=p[8+i];
        break;
    case 0x409d0005u: /* +35650f8 */
        if(len!=12)return -80;
        pipeline8.setting409d=get32(p+8);
        break;
    case 0x40730005u: /* +3567464 */
        if(len!=12||get32(p+8)>1)return -75;
        pipeline8.pipe4073=p[8];
        if(p[8]){
            pipeline8.client=get32(p+4);
            pipeline8.state_request++;
        }
        break;
    case 0x40140005u: /* +3565800, sent by +3565ecc */
        if(len!=24)return -76;
        for(u32 i=0;i<16;i++)pipeline8.format[i]=p[8+i];
        pipeline8.format_ticket=get32(p+4);
        break;
    case 0x40c80005u: /* +355fb80 */
        if(len!=328)return -77;
        for(u32 i=0;i<320;i++)pipeline8.table[i]=p[8+i];
        break;
    case 0x40570005u: /* +355fce8 */
        if(len!=12)return -78;
        pipeline8.selector=p[8];
        break;
    default:return 0;
    }
    return mode_completed8(r,p,head);
}
