/* SPDX-License-Identifier: GPL-2.0-or-later
 * Include after value() in pair/ap-watch.c. Append ui-sites.inc to probes.
 * In event(), immediately after k: if (probes[k].label[0]=='@') {
 *     ui_event9(cpu,v,k); return;
 * }
 * 4.00 read-only input observations only. No calls or guest state changes.
 * Event number, not CPU number, is the link across AP scheduler migration.
 */
_Static_assert(G_N_ELEMENTS(probes)<=G_N_ELEMENTS(hits),"increase AP probe slots");
_Static_assert(G_N_ELEMENTS(probes)<=G_N_ELEMENTS(matched),"increase AP match slots");
static bool ui_words9(struct View *v,uint64_t address,void *p,unsigned size)
{
    if(!v->buf || address<0x10000 || address>0x8000000000ULL-size || (address&3))return false;
    g_byte_array_set_size(v->buf,0);
    if(!qemu_plugin_read_memory_vaddr(address,v->buf,size) || v->buf->len!=size)return false;
    memcpy(p,v->buf->data,size);
    return true;
}
static void ui_event9(unsigned cpu,struct View *v,unsigned k)
{
    const unsigned pc=probes[k].offset;
    uint32_t x[4]={0},a=0,b=0,c=0,code=0;
    uint64_t ip=0;
    switch(pc){
    case 0x1ec7704: /* input dispatcher x1 points to normalized 32-byte event */
        if(!ui_words9(v,value(v,1),x,sizeof x))return;
        code=x[0];
        if(code>0x40 && code!=0x1ab && code!=0x8d)return;
        a=x[2];b=x[3];c=(uint32_t)value(v,13)&255;
        break;
    case 0x1ec785c: /* converted first event and busy count */
    case 0x1ec78c8:
    case 0x1ec78dc:
        if(!ui_words9(v,value(v,5)+0x60,&code,4))return;
        if((code>>24)!=2)return;
        if(!ui_words9(v,value(v,9)+0x438,&a,4))return;
        if(pc!=0x1ec785c)b=(uint32_t)value(v,0)&255;
        break;
    case 0x1ec7610: /* typed event after the last remap before dispatch */
        if(!ui_words9(v,value(v,7),x,sizeof x) || x[0])return;
        code=x[2];a=x[3];
        break;
    case 0x1ec6a34: /* event to layer handler, with possibly remapped W2 */
        if(!ui_words9(v,value(v,9),x,sizeof x) || x[0])return;
        code=x[2];a=(uint32_t)value(v,2);ip=value(v,13);
        break;
    case 0x1ec6a4c: /* return of BLR X3 → layer, screen, handled */
        if(!ui_words9(v,value(v,2),x,sizeof x) || x[0])return;
        code=x[2];a=(uint32_t)value(v,0);b=(uint32_t)value(v,1);
        c=(uint32_t)value(v,13)&255;
        break;
    default:return;
    }
    if(pc!=0x1ec7704 && (code>>24)!=2)return;
    bool menu=pc==0x1ec7704 ? code==0x13 || code==0x1ab :
                   code==0x0201000f || code==0x02010010;
    unsigned n=__atomic_fetch_add(&hits[k],1,__ATOMIC_RELAXED);
    if(n>=2048 && !menu)return;
    fprintf(out,"%"PRId64" %u ui %s %08x %x %x %x %"PRIx64"\n",
            g_get_monotonic_time(),cpu,probes[k].label+1,code,a,b,c,ip);
}
