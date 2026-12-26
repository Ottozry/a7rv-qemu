/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual remote screen. The original LIRO service owns 0x8280074d.
 * The AV client consumes the remote DMM handle at +8 and reads through
 * +27. The other reply fields are hypotheses. BAR0 is volatile here.
 */
#define PANEL_REMOTE 0x9281074eu
#define PANEL_LOCAL  0x8280074du
#define PANEL_BAR    0xe0000000u
/* Fixed, independent of the two 512 KiB media leases at 0x8400/1.
 * icdt.ko +0x2c8 distinguishes remote handles by bit 15 then calls
 * DMM 0x2a with a temporary queue in group 0x282 for a 64-bit extent. */
#define PANEL_ID     0x8402u
#ifdef R5_CARD
#define PANEL_CAP    0x200000u /* Other BAR offsets belong to ICDT and SDF. */
#else
#define PANEL_CAP    0x1000000u
#endif
#ifdef R5_LIRO_DISPLAY
/* OSAL delivery is serialized by the caller's queue lock. Only one
 * outstanding lease. Presentation is distinct from PCI completion. */
static struct {u32 owner,queried,presents;} r5_panel;
#endif
#ifdef R5_PANEL_HANDLE
static int panel_extent(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task || !p || (src&0xfffff000u)!=0x82826000u || !(src&0xfffu) ||
       len!=40 || get32(p)!=0x2a || get32(p+8)!=PANEL_ID)return 0;
#ifdef R5_LIRO_DISPLAY
    if(r5_panel.owner!=task||r5_panel.queried)return 0;
    r5_panel.queried=1;
#endif
    r->op=0x2a;
    r->n=40;
    r->w[0]=0x802a;
    r->w[2]=1;
    r->w[3]=PANEL_ID;
    r->w[6]=PANEL_BAR;
    r->w[8]=PANEL_CAP;
    return 1;
}
#endif
static int remote_panel(struct response *r,u32 task,u32 src,const u8 *p,u32 len) {
    if(!task || !p || len!=8 || get32(p+4))return 0;
    u32 op=get32(p);
    if(op==0x2001 && (src&0xfffff000u)==0x82806000u && (src&0xfffu)){
#ifdef R5_LIRO_DISPLAY
        if(r5_panel.owner)return 0;
        r5_panel.owner=task;
        r5_panel.queried=0;
#endif
        r->op=op;
        r->n=32;
        r->w[0]=0x6001;
#ifdef R5_PANEL_HANDLE
        r->w[2]=PANEL_ID;
#else
        r->w[2]=PANEL_BAR; /* Negative control. ICDT must reject this. */
#endif
        return 1;
    }
    /* Presentation notification is one-way. It is not a DMA receipt. */
    if(op==0x2002 && src==PANEL_LOCAL){
#ifdef R5_LIRO_DISPLAY
        if(r5_panel.owner!=task || !r5_panel.queried)return 0;
        r5_panel.owner=0;
        r5_panel.queried=0;
        r5_panel.presents++;
#endif
        r->op=op;
        return 1;
    }
    return 0;
}
