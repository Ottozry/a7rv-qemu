/* Emit bounded CP notifications on the PCI endpoint, through pcie-if.ko.
 * Each notification occupies its own descriptor until the AP retires it. */
static int cp_notify(struct r5_peer *p,unsigned code)
{
    struct r5_msg m={.destination=CAM_BACKGROUND,.source=IMAGE_CLIENT};
    struct response out={.op=code};
    uint32_t *v=out.w;
    v[0]=(code<<16)|6;
    switch(code){
        case 0x2044:
            out.n=160;
            v[2]=1;
            v[6]=v[8]=v[10]=v[12]=10;
            v[9]=v[11]=350;
            memcpy(v+13,"Virtual 35mm F4",16);
            break;
        case 0x204a:
            out.n=12;v[2]=0;
            break;
#ifdef R5_NATIVE_AE
        case 0x201b:case 0x200e:case 0x2036:case 0x201d:
            out.n=r5_native_payload(code,(uint8_t*)v);
            if(!out.n)return -1;
            break;
#else
        case 0x201b:
            out.n=20;
            v[2]=cp.av;v[3]=400u<<16;v[4]=1600;
            break;
        case 0x200e:
            out.n=40;
            v[2]=1;v[3]=cp.tv;
            v[4]=1;v[5]=4000;v[6]=30;v[7]=1;
            break;
        case 0x2036:
            out.n=12;v[2]=cp.iso;
            break;
        /* m_ev_error_msg. The AP translates signed byte 10 using its
         * 49-entry 1/3-stop table when byte 11 is 3, or 1/2 when 2.
         * No spot-lock or out-of-range override. */
        case 0x201d:
            out.n=16;v[2]=((unsigned)(uint8_t)cp.meter<<16)|(3u<<24);
            break;
#endif
        default:return -1;
    }
    if(post_response(p,0,&m,&out))return -1;
    cp.transmitted++;
    if(cp.transmitted<=100)fprintf(p->log,"IM_SEND n=%u at=%u op=%x len=%u av=%u tv=%u iso=%u\n",
         cp.transmitted,p->presents,code,out.n,cp.av,cp.tv,cp.iso);
    return 0;
}
void r5_imaging_tick(struct r5_peer *p)
{
    if(!lv.mem||!cp.armed||!camera.ready||!r5_panel.presents||p->stopped)return;
    sensor_input();
    service_assignments(p);
    if(!lv.initialized){
        if(!lv.visible||!lv.mp||!lv.gate)return;
        lv.initialized=lv.dirty=1;
#ifdef R5_NATIVE_AE
        cp.pending=17;
#else
        cp.pending=63;
#endif
        fprintf(p->log,"IM_LIVE serial=%u mode=%u gate=%u\n",lv.serial,lv.mode,lv.gate);
    }
    meter_scene(p);
#ifdef R5_NATIVE_AE
    if(!r5_native_service(p))return;
#else
    if(lv.dirty)update_optics();
#endif
    if((++lv.cycles&1)==0)sensor_frame(p);
    if(!cp.pending||p->queue[0].pending>=8)return;
    static const uint32_t codes[]={0x2044,0x201b,0x200e,0x2036,0x204a,0x201d};
    unsigned i=(unsigned)__builtin_ctz(cp.pending);
    if(cp_notify(p,codes[i]))return;
    cp.pending&=~(1u<<i);
    p->raised[0]++;
    p->signal_ap(0);
}
