/* SPDX-License-Identifier: GPL-2.0-only
 * Register selection from the 4.00 constructor at 751da2. The RAM-backed
 * Most values here are control latches only. Timed ZPD and PIG
 * producers live in raster.inc and pig.inc. Register programming
 * alone must never complete a request.
 */
#include "sgc.inc"
#include "aif.inc"
#include "cam-params.inc"
#include "cam-scatter.inc"
#include "cam-pipeline.inc"
typedef struct {
    MemoryRegion bar;
    SgcB sgc;
    AifB aif;
    unsigned ports;
    uint32_t base;
    unsigned writes;
    unsigned length;
    unsigned sgc_writes;
    unsigned iif_events;
    unsigned dec_events;
    unsigned pipe_events;
    unsigned dither_seen, geometry_events;
    uint32_t ab_shadow[28+10];
    unsigned ab_edges;
    unsigned pfr_arms[2];
    unsigned fopd_arms[4];
    int64_t iif_until[8];
    QEMUTimer *pfr;
    unsigned zpd_generation;
    qemu_irq zpd_irq,zpd_local;
    void (*arm)(void *);
    void *opaque;
    void (*notify)(void *);
    void *client;
    uint32_t slots[];
} FrontB;
static FrontB *capture_iif_b,*capture_zpd_b;
static FrontB *l2_ydet_c;
static FrontB *pig_ctrl_b[3],*pig_ports_b[3];
static FrontB *tdl_ports_b;
static uint32_t *tdl_live_b;
static void zpd_irq_b(FrontB *s)
{
    if(s->zpd_irq)qemu_set_irq(s->zpd_irq,!!(s->slots[0x904/4]&s->slots[0x908/4]&0x11));
    if(s->zpd_local)qemu_set_irq(s->zpd_local,!!(s->slots[0]&s->slots[2]&0x110));
}

/* PFR local initialization operation at 258bd4. The driver enables
 * only the local path, sets a 1 x 1 extent then polls both bits.
 * Model a request strobe followed by busy and idle. The 1 us latency
 * is provisional. A real image job needs a separate device backend. */
static void pfr_idle_b(void *o)
{
    FrontB *s=o;
    s->slots[0x810/4]=0;
    fprintf(stderr,"R5CP9 PFR local idle base=%x time=%"PRId64"\n",s->base,now9());
}
static MemTxResult pfr_start_b(FrontB *s,unsigned off,uint32_t v)
{
    /* 74b69c/74b6f0 arm one or two streaming units. Bit 0 means
     * requested, bit 16 means running (74b70e/74b728). Keep START
     * asserted until real input can be accepted, never use the local
     * test timer to acknowledge a frame. Reassertion is idempotent. */
    if(!(s->slots[0x808/4]&1)){
        unsigned lane=(off==0xa10);
        uint32_t *q=&s->slots[off/4];
        if(v!=1 || !q[-4] || !(s->slots[0x120/4]&0x79) || (*q&0x10000))
            return MEMTX_ERROR;
        unsigned n=++s->pfr_arms[lane];
        if(n<=8 || !(n&(n-1)))fprintf(stderr,
            "R5CP9 PFR stream base=%x off=%x old=%x window=%x ctl=%x n=%u time=%"PRId64"\n",
            s->base,off,*q,s->slots[0x880/4],s->slots[0x808/4],n,now9());
        *q=1;
        return MEMTX_OK;
    }
    if(off!=0x810)return MEMTX_ERROR;
    if(v!=1 || s->slots[0x810/4] || s->slots[0x880/4]!=0x10001 ||
       s->slots[0x800/4]!=1 || !(s->slots[0x808/4]&1) || s->slots[0x120/4]!=0x79){
        fprintf(stderr,"R5CP9 PFR unsupported request base=%x value=%x size=%x\n",
                s->base,v,s->slots[0x880/4]);
        return MEMTX_ERROR;
    }
    s->slots[0x810/4]=0x10000;
    timer_mod(s->pfr,now9()+1000);
    fprintf(stderr,"R5CP9 PFR local busy base=%x time=%"PRId64"\n",s->base,now9());
    return MEMTX_OK;
}
static bool front_slot_b(uint32_t bank, unsigned offset)
{
    if(scatter_b(bank,offset) || pipe_param_b(bank,offset))return true;
    switch(bank){
    case 0xf348: /* 753142, 74e09e, 25b454, 74c656. Two lanes, stride 0x2000. */
        /* 751e26..751e62 construct four TestPg instances. The
         * 25b46c page offset is in addition to 753910's +7000. */
        if(offset>=0x7000 && offset<0xb000)
            return !(offset&0xfff) || (offset&0xfff)==0x10;
        /* 25bb86 RMW lane selection, 25cfc6 / 25d032..25d148
         * and 25d930 scatter + 753874 one-shot polarity selection. */
        if(offset==0x30 || offset==0x74 ||
           (offset>=0x100 && offset<=0x130))return true;
        /* IifDec::On and register scatter: 74c722/74c6fa,
         * d118b4 (17 words), 25d914 (two sets of seven), 25bd26. */
        if(offset>=0x1400 && offset<0x1600){
            unsigned k=offset&255;
            return k<=0x38 || (k>=0x40 && k<=0x54);
        }
        if(offset>=0x3000 && offset<0x6000){
            unsigned o=offset&0x1fff;
            switch(o){
            case 0x1004:case 0x1008:case 0x1100:case 0x1104:
            case 0x1204:case 0x1304:case 0x1604:case 0x1a04:case 0x1e04:
            case 0x1418:case 0x141c:case 0x1818:case 0x181c:
            case 0x1518:case 0x151c:case 0x1918:case 0x191c:
            case 0x1c10:case 0x1c14:case 0x1c18:
            case 0x1d10:case 0x1d14:case 0x1d18:return true;
            }
        }
        /* Iif/IifClv/IifZpd. Four pairs with +0x100 strides from
         * 25b464; loaded from d11aec, d11bf4, d11ce4, d11d9c, 25da64. */
        if(offset>=0x1800 && offset<0x2000){
            unsigned k=offset&255;
            if(k==0 || (k>=12 && k<=24))return true;
            if(offset<0x1c00)
                return (k>=0x20 && k<=0x40) || (k>=0x48 && k<=0x50) ||
                       (k>=0x58 && k<=0xc4) || (k>=0xd0 && k<=0xd8) || k==0xe0;
            return k==0x20 || (k>=0x28 && k<=0x40) || (k>=0x48 && k<=0xac);
        }
        /* Sgc1::Execute +25c890..25ca3e, +7534c8..753748.
         * Bank 0 only. 252e0e labels ACT, START, STATUS, HQVQ,
         * FQ and HVCYC. Keep holes and reserved writes visible. */
        if(offset>=0x1090 && offset<=0x10f4)return true;
        switch(offset){
        /* 25bfa6/25c0ba clear pending, then enable sets at 50/54.
         * 74ea3c/74eae4 clear enables when unsubscribing. */
        case 0x3c:case 0x48:case 0x4c:case 0x50:case 0x54:
        case 0x1000:case 0x1008:case 0x100c:case 0x1010:
        case 0x1014:case 0x1018:case 0x101c:case 0x1020:case 0x1024:
        case 0x1030:case 0x104c:case 0x1058:case 0x1064:
        case 0x1068:case 0x106c:case 0x1070:case 0x1078:
        case 0x1080:case 0x1084:case 0x1088:
        case 0: case 4: case 0x10: case 0x14: case 0x38: case 0x70: case 0x80: case 0x84: case 0x8c:
        case 0x1004: case 0x1038: case 0x103c: case 0x1040: case 0x1044:
        case 0x1048: case 0x1050: case 0x1054: case 0x1060: case 0x108c:
        case 0x1104: case 0x1448: case 0x1548: return true;
        }
        if(offset<0x3000 || offset>=0x6000)return false;
        return ((offset&0x1f00)==0x1200 || (offset&0x1f00)==0x1300 ||
                (offset&0x1f00)==0x1e00) && (offset&255)>=0x28 && (offset&255)<=0x38;
    case 0xf580: /* ZpdPre, three ZpdAif ports. 743006..743028 */
        if(offset>=0x200 && offset<0x380){
            unsigned k=offset&127;
            return k<=8 || k==0x14 || k==0x18 || (k>=0x20 && k<=0x44);
        }
        switch(offset){
        case 0: case 4: case 8: case 0x800: case 0x804: case 0x808: case 0x80c:
        case 0x810: case 0x814: case 0x820: case 0x824: case 0x904: case 0x908:
        case 0xa00: case 0xb84: case 0xb88: case 0xc00: case 0xc08: case 0xc10:
        /* Parameter scatter at 25dc20, then 753c74..753d2e */
        case 0xc20: case 0xc28: case 0xc2c: case 0xc38: case 0xc3c:
        case 0xc40: case 0xc44: case 0xe10: case 0xe14: case 0xed0:
        case 0xf00: case 0xf04: case 0xf08: case 0xf0c: case 0xf10:
        case 0xf18: case 0xf1c: case 0xf24: case 0xf28: case 0xf2c:
        case 0xf30: case 0xf34: return true;
        }
        /* ZPD packed four rectangles (7658ce..7658e6), limits and
         * gains (76592a..76595e), including concurrent SMP writes. */
        if(offset>=0xd00 && offset<=0xd38)return true;
        if(offset==0xd44)return true; /* local 7778 subtracts discarded samples */
        return offset==0x818 || offset==0xe00 || offset==0xe18 ||
               /* ZPD table counts (25ec42) and 24 row offsets
                * programmed via the jump tables at 25e664..25eab4. */
               (offset>=0xe1c && offset<=0xec4) || offset==0xed4;
    case 0xf358:
        /* FopdTrig x4, 7526c4..7526fe, 74d6c8. */
        if(offset>=0x500 && offset<0x600){
            unsigned k=offset&63;
            return k==0x14 || k==0x18 || k==0x1c;
        }
        /* 75271c, 752736, 75274a: Rcraw 0..2. The three geometry
         * blocks have the same layout (25ac08..25af4e). */
        if(offset>=0xd00 && offset<0x1000){
            unsigned k=offset&255;
            return k==0 || k==0x10 || k==0x20 || k==0x2c ||
                   (k>=0x40 && k<=0x48) || (k>=0x50 && k<=0x70);
        }
        /* 25b0c0..25b13c and 25b21a..25b2b4. */
        if(offset==0x1520 || offset==0x1528 || offset==0x152c ||
           offset==0x1544 || offset==0x1548 || offset==0x19b8 ||
           offset==0x1720 || offset==0x1728 || offset==0x172c ||
           offset==0x1738 || offset==0x173c || offset==0x1784)return true;
        /* 765c20..7674ae: settings consumed during HS processing.
         * Include long-distance literal loads at 766dd4 and 767310.
         * A parameter write is not an AF measurement. */
        if((offset>=0x850 && offset<=0x914 && offset!=0x8c4) ||
           (offset>=0x920 && offset<=0x92c) ||
           (offset>=0xc0c && offset<=0xc24))return true;
        unsigned bit=(offset&255)/4;
        switch(offset&0xff00){
            case 0x1000: return true; /* 76606c and 76608c/94 (+100c) */
            case 0x1100: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 76622e */
            case 0x1200: return (UINT64_C(0xffffffffffffffff) >> bit)&1; /* 766772 */
            case 0x1300: return (UINT64_C(0x000000dfffffffff) >> bit)&1; /* 7660a2 */
            /* 74d654..74d6be share this page with HS. Keep both
             * activation and start readable independently of parameters. */
            case 0x1500: return (UINT64_C(0x00000003f7f80011) >> bit)&1; /* 766e04 and 7671d4/f2 */
            case 0x1600: return (UINT64_C(0x0000ffffffffffff) >> bit)&1; /* 766e36 */
            case 0x1900: return (UINT64_C(0x000f80000000000f) >> bit)&1; /* 767458 */
            /* 7673ae..7673d0, 9 and 14 consecutive words. */
            case 0x1a00: return (UINT64_C(0x00001fffffff7fff) >> bit)&1; /* 767276 */
            case 0x1b00: return (UINT64_C(0x000003ff00000000) >> bit)&1; /* 7673de */
        }
        /* FopdAf/Rcraw/Sdev/Frm/Vatr, 74ccf0..74d7a2. */
        switch(offset){
        case 0x400:case 0x410:case 0x420:case 0x428:case 0x42c:
        case 0x600:case 0x604:case 0x608:case 0x60c:case 0x628:case 0x62c:
        case 0x700:case 0x704:case 0x708:case 0x70c:
        /* 7501f4..750f22: four pairs of source selectors, separate
         * W1C and enable per IRQ at 7513ac..75155a. */
        case 0x718:case 0x71c:case 0x720:case 0x724:case 0x728:
        case 0x72c:case 0x730:case 0x734:case 0x738:case 0x73c:
        case 0x764:case 0x768:case 0x774:case 0x778:
        case 0x784:case 0x788:case 0x794:case 0x798:
        case 0x7bc:case 0x7c0:case 0x7c4:case 0x7c8:case 0x7cc:
        case 0x804:case 0x808:case 0x814:case 0x818:
        case 0x820:case 0x824:case 0x828:case 0x82c:case 0x830:case 0x834:
        case 0x838:case 0x83c:case 0x844:case 0x848:case 0x84c:
        case 0xa00:case 0xa04:case 0xa08:case 0xa0c:case 0xa18:case 0xa1c:case 0xa20:
        case 0xb80:case 0xb84:case 0xb88:
        case 0x800:case 0x80c:case 0x840:
        case 0xb10:case 0xb18:case 0xb1c:case 0xb28:case 0xb2c:case 0xb30:
        case 0xb90:case 0xb94:case 0xba0:case 0xc00:case 0xc04:case 0xc08:case 0xc28:
        case 0x1400:case 0x1404:case 0x1408:case 0x1410:
        case 0x1700:case 0x1710:case 0x1740:return true;
        default:return false;
        }
    case 0xf340: /* 74c8be..74c8dc routes 0, 1, 2 */
        return offset==0 || offset==8 || (offset>=0xa0 && offset<=0xb4);
    case 0xf3c0:return offset==0 || offset==8;
    default: break;
    }
    /* 74ae0e..74c796, 258c0e. Matched pipeline instances. */
    /* aafa12/aafa26, 757d98 & 757e66. Allow only parameter accesses,
     * not the +ab04 command or the +ab80..aba4 results. */
    if(bank==0xf383 || bank==0xf393 || bank==0xf3a3 || bank==0xf3c3){
        if((offset>=0xaad8 && offset<=0xaaf0) || offset==0xab00 ||
           (offset>=0xabe4 && offset<=0xabf0))return true;
    }
    /* 767cb8 fills four channel base pointers. aa1bbe configures the
     * second pair at reset; 759ca0, 7596d0 and 759978 select the fields.
     * aa2826 writes two 512-entry, 16-bit tables on a 32-bit bus. */
    if((bank==0xf341 || bank==0xf351 || bank==0xf361 || bank==0xf3c1) &&
       (offset==0x108 || offset==0x10c || offset==0x5c04 ||
        offset==0x5c48 || offset==0x5ca8 || offset==0x5c00 || offset==0x5d38 ||
        (offset>=0x5c20 && offset<=0x5c2c) ||
        (offset>=0x7000 && offset<0x7800) || (offset>=0x8000 && offset<0x8800)))
        return true;
    if((bank==0xf341 || bank==0xf351 || bank==0xf3c1) &&
       (offset==0x5000 || offset==0x5008 ||
        (offset>=0x5100 && offset<=0x5130) || offset==0x5140 ||
        (offset>=0x5148 && offset<=0x518c)))return true;
    /* 751eee..7520ce and 752182..75238a. Instance 1 CamHead,
     * 2 CamArc/Cas/Dcv/Nrv, 3 CamNrs/Sig/Lrc/Dev. */
    if(bank==0xf341 || bank==0xf351 || bank==0xf3c1){
        if(head_param_b(offset))return true;
        /* 759f00/12/24: three independent 61-word coefficient tables. */
        if(offset>=0x5900 && offset<0x5c00 && (offset&255)<0xf4)return true;
        /* 7544c4..754574, six independently selected LUT pages. */
        if(offset>=0x9000 && offset<0xf000)return true;
        switch(offset){
        case 0x1a0:case 0x1d4:return true;
        /* 12e426..12e492: per-path geometry, packed by CamHead. */
        case 0x514:case 0x508:case 0x530:case 0x534:
        case 0x550:case 0x540:case 0x578:case 0x57c:
        case 0x614:case 0x608:case 0x630:case 0x634:
        case 0x714:case 0x708:case 0x730:case 0x734:
        case 0x818:case 0x808:case 0x840:case 0x844:return true;
        case 0x158:case 0x15c:case 0x1d0:case 0x400:case 0x408:
        case 0x40c:case 0x410:case 0x46c:return true;
        }
    }
    if(bank==0xf382 || bank==0xf392 || bank==0xf3c2){
        switch(offset){
        case 0x108:case 0x10c:case 0x110:case 0x114:case 0x118:case 0x11c:
        case 0x120:case 0x124:case 0x158:case 0x15c:case 0x160:case 0x164:
        case 0x168:case 0x16c:case 0x170:case 0x174:case 0x1a0:case 0x1a8:
        case 0x1e0:case 0x400:case 0x410:case 0x500:case 0x510:
        case 0x600:case 0x610:case 0x700:case 0x710:case 0x730:case 0x734:
        case 0x748:case 0x800:case 0x810:case 0x83c:case 0x900:case 0x910:
        /* 251e80..251ea8 configure CAS, DCV and NRV. */
        case 0x1a4:case 0x1ac:case 0xc0b0:
        case 0x95c:case 0xd730:case 0xd840:return true;
        }
    }
    if(bank==0xf383 || bank==0xf393 || bank==0xf3c3){
        /* Bulk parameter stores via 5f51bc. Leave command ab04 and
         * measurement readback outside the writable ranges. */
        /* 755bd6/da/de: 2 x 6 words after the bd00 transfer.
         * 757bd8..757bfa: tables of 9 + 14 words next to aa50. */
        if((offset>=0xbc0c && offset<0xbc3c) ||
           (offset>=0xaa54 && offset<0xaab0))return true;
        if((offset>=0xbd00 && offset<0xbf00) || /* 755bc2 */
           (offset>=0xab08 && offset<0xab78) || /* 757dbe */
           (offset>=0xabb0 && offset<0xabd8))return true;
        /* 75708e..75710c. Gaps are reserved. */
        if(offset>=0xd000 && offset<0xd880){
            static const unsigned ends[]={0x12c,0x2c,0xf0,0xf0,0xc0,0xc8,0xa0,0xa0,0x80};
            return (offset&255)<ends[(offset-0xd000)>>8];
        }
        switch(offset){
        case 0x108:case 0x10c:case 0x110:case 0x114:case 0x118:case 0x11c:
        case 0x15c:case 0x160:case 0x164:case 0x168:case 0x16c:
        case 0x1a0:case 0x1a4:case 0x1a8:case 0x1ac:case 0x1d0:case 0x1d4:
        case 0x400:case 0x410:case 0x830:case 0x834:case 0x878:case 0x87c:
        case 0x890:case 0xa00:case 0xa10:case 0xb00:case 0xb10:
        /* 8cc49a/8cc4a4 submit adjacent halfwords to 765642 and
         * 7571f6. Their getters 765656/757200 unpack the same words. */
        case 0xb84:case 0xb88:case 0x904:
        /* Low offsets beside 7488/7100, not in movw scatter indices. */
        case 0x1fc:case 0x488:case 0x48c: /* 763ca0, 763d92/96 */
        /* 258df8 tiling and 258e92,2590ac..2591xx auxiliary window. */
        /* 259b00 CamSig seed pair, 259a74..259af6 channel selectors. */
        case 0x89f0:case 0x89f8:case 0x4108:case 0x5100:case 0x5104:
        case 0x6100:case 0x6104:
        case 0x9050:case 0xa020:case 0xaa00:case 0xbbc0:case 0xbbc4:
        case 0xae00:case 0xae04:case 0xae08:case 0xae0c:
        case 0xae10:case 0xae14:case 0xae18:case 0xae1c:
        case 0x8800:case 0x8804:case 0x8808:case 0x8810:case 0xdf40:
            return true;
        }
    }
    switch(offset){
    case 0x100: case 0x104: case 0x150: case 0x154:
        return bank==0xf341 || bank==0xf351 || bank==0xf382 || bank==0xf383 ||
               bank==0xf392 || bank==0xf393 || (bank>=0xf3c1 && bank<=0xf3c3);
    /* Channel selection and bypass in 74c0ec..74c628. */
    case 0x3900: case 0x3904: case 0x3f08: case 0x3f0c: case 0x3f10: case 0x3f14:
    case 0x2100: case 0x2104:
    case 0x2000: case 0x2004:
        return bank==0xf341 || bank==0xf351 || bank==0xf3c1;
    case 0x4100: case 0x4104: /* 74c422, 74c530, 74c642 */
    case 0x3100: case 0x3104: case 0x3108:
    case 0x3000: case 0x3004:
        return bank==0xf382 || bank==0xf383 || bank==0xf392 || bank==0xf393 ||
               bank==0xf3c2 || bank==0xf3c3;
    case 0: case 8: case 0xa0: case 0xa8: case 0xac: case 0xb0: case 0x158:return true;
    case 0x160:if(bank==0xf3c2)return true; /* fall through */
    case 0x168: case 0x170:if(bank==0xf382 || bank==0xf392)return true; /* fall through */
    case 4: case 12: case 0x68: case 0x6c: case 0x120: case 0x124: case 0x174:
    case 0x1d8: case 0x464: case 0x800: case 0x808: case 0x810: case 0x880:
        return bank==0xf383 || bank==0xf393 || bank==0xf3c3;
    case 0xc014:return bank==0xf382 || bank==0xf392;
    default:return false;
    }
}
static MemTxResult front_access_b(FrontB *s, hwaddr a, uint64_t *v, unsigned n, bool wr)
{
    unsigned b=s->base>>16, off=(s->base&0xffff)+a;
    if(s->ports){
        if(n==4 && (a<0x200 || (s->ports&(1u<<((a-0x200)>>7)))) &&
           aif_access_b(&s->aif,s->base,8,a,v,wr))return MEMTX_OK;
        fprintf(stderr,"R5CP9 front AIF unhandled %c addr=%x size=%u\n",
                wr?'W':'R',s->base+(unsigned)a,n);
        return MEMTX_ERROR;
    }
    if(!(s->base&0xffff) && (b==0xf341 || b==0xf351 || b==0xf382 || b==0xf392 ||
       b==0xf383 || b==0xf393 || (b>=0xf3c1 && b<=0xf3c3)) &&
       (off<=0x28 || off==0x38 || off==0x40 || off==0x48 ||
        off==0x58 || (off>=0x68 && off<=0x74) || off==0xa4)){
        if(n!=4 || (off&3))return MEMTX_ERROR;
        uint32_t *x=&s->slots[off/4];
        /* 74f186, 74f27e, 74f38e, 74f488. Disarm, set source,
         * enable interrupt if subscribed, arm. Pending W1C at 751368.
         * No channel has completed until an actual producer runs. */
        if(!wr)*v=*x;
        /* 74acfa sets +8 then +0. 74ad60 and 74b126..74b182
         * release individual bits via +4 and +c for all three stages. */
        else if(off<0x10){
            if(off&4)x[-1]&=~*v;
            else *x|=*v;
        }
        else if(off==0x10)x[1]&=~(*v&15);
        else if(off==0x14)*x|=*v&15;
        else if(off==0x68 || off==0x6c)*x&=~*v;
        /* CamCtrl 74b1b6, 74b244, 74b3a4, 74b4f6. */
        else *x=(off==0x74 || off==0x28)?*v&255:*v;
        if(wr && s->notify && off>=0x68 && off<=0x74)s->notify(s->client);
        if(wr && (++s->pipe_events<=40 || !(s->pipe_events&(s->pipe_events-1))))
            fprintf(stderr,"R5CP9 route bank=%x off=%x value=%x time=%"PRId64"\n",
                    b,off,(unsigned)*v,now9());
        return MEMTX_OK;
    }
    /* 765774..76578a clears the local lookup RAM, byte-addressable. */
    if(s->base==0xf5808000){
        if(a+n>s->length || (off&(n-1)))return MEMTX_ERROR;
        uint32_t *word=&s->slots[a>>2];
        if(wr)*word=deposit32(*word,8*(off&3),8*n,*v);
        else *v=extract32(*word,8*(off&3),8*n);
        return MEMTX_OK;
    }
    /* 757dbe..757de6: two arrays (28 + 10) followed by a 1/0
     * load strobe. Latch the coefficients on the rising edge. The
     * measurement ports at ab80..aba4 remain independent, RO, reset. */
    if((b==0xf383 || b==0xf393 || b==0xf3c3) && off==0xab04){
        if(n!=4 || a+0xd4>s->length)return MEMTX_ERROR;
        uint32_t *latch=&s->slots[a/4];
        if(!wr){*v=*latch;return MEMTX_OK;}
        if(*v>1)return MEMTX_ERROR;
        if(*v && !*latch){
            memcpy(s->ab_shadow,latch+1,28*4);
            memcpy(s->ab_shadow+28,latch+43,10*4);
            unsigned seq=++s->ab_edges;
            if(seq<8 || !(seq&(seq-1)))
                fprintf(stderr,"R5CP9 coeff bank=%x n=%u words=%x,%x time=%"PRId64"\n",
                        b,seq,s->ab_shadow[0],s->ab_shadow[28],now9());
        }
        *latch=*v;
        return MEMTX_OK;
    }
    /* 759fda reads 15 words through 521fc8, 758c28 reads 40 words.
     * Expose reset latches only. A read here is not a measurement. */
    if(((b==0xf341 || b==0xf351 || b==0xf3c1) && off>=0x5860 && off<0x589c) ||
       ((b==0xf383 || b==0xf393 || b==0xf3c3) &&
        ((off>=0xa700 && off<0xa7a0) ||
         /* 43ea4c calls 757dee before any ab04 strobe. Two groups
          * of RO outputs, 4 and 6 words. Reset, no result synthesis. */
         (off>=0xab80 && off<=0xaba4)))){
        if(wr || n!=4 || (a&3) || a+4>s->length)return MEMTX_ERROR;
        *v=s->slots[a/4];
        if(off==0x5860 || off==0xa700 || off==0xab80 || off==0xab90)
            fprintf(stderr,"R5CP9 readback bank=%x off=%x time=%"PRId64"\n",b,off,now9());
        return MEMTX_OK;
    }
    if((off&(n-1)) || a>=s->length || (wr && n!=4) || !front_slot_b(b,off&~3)){
        fprintf(stderr,"R5CP9 front unhandled %c addr=%x size=%u\n",wr?'W':'R',
                s->base+(unsigned)a,n);
        return MEMTX_ERROR;
    }
    uint32_t *x=&s->slots[a>>2];
    if(wr && (b==0xf341 || b==0xf351 || b==0xf3c1) &&
       (off==0x514 || off==0x508 || off==0x530 || off==0x534) &&
       ++s->geometry_events<=16)
        fprintf(stderr,"R5CP9 geometry bank=%x off=%x value=%x time=%"PRId64"\n",
                b,off,(unsigned)*v,now9());
    if(scatter_b(b,off)){
        if(!wr){*v=extract32(*x,8*(off&3),8*n);return MEMTX_OK;}
        *x=*v;
        if(++s->pipe_events<=40 || !(s->pipe_events&(s->pipe_events-1)))
            fprintf(stderr,"R5CP9 scatter bank=%x off=%x value=%x time=%"PRId64"\n",
                    b,off,(unsigned)*v,now9());
        return MEMTX_OK;
    }
    if((s->base&0xffff)==0x4000 && wr){
        /* The parameter pages now own these exact dither pairs. */
        static const uint16_t pairs[]={0x4574,0x66f0,0x62b0,0x4618,0x4024,0x4644};
        for(unsigned i=0;i<G_N_ELEMENTS(pairs);i++)if(off==pairs[i] || off==pairs[i]+4u){
            *x=*v;
            if(!(s->dither_seen&(1u<<i)) && *x && x[off==pairs[i]?1:-1]){
                s->dither_seen|=1u<<i;
                fprintf(stderr,"R5CP9 dither pair=%x time=%"PRId64"\n",s->base+pairs[i]-0x4000,now9());
            }
            return MEMTX_OK;
        }
    }
    if((s->base&0xffff)==0x4000 && wr &&
       (++s->pipe_events<=16 || !(s->pipe_events&(s->pipe_events-1))))
        fprintf(stderr,"R5CP9 head params bank=%x off=%x value=%x n=%u time=%"PRId64"\n",
                b,off,(unsigned)*v,s->pipe_events,now9());
    if(b==0xf348){
        if(off>=0x7000){
            if(!wr)*v=*x;
            else if(off&0x10)*x=*v&0x3fff3fff;
            else if(*v&~0xf1u)return MEMTX_ERROR;
            else{
                if((*v^*x)&1)fprintf(stderr,
                    "R5CP9 TestPg channel=%d enable=%d time=%"PRId64"\n",
                    (int)(off>>12)-7,(int)(*v&1),now9());
                *x=*v;
            }
            return MEMTX_OK;
        }
        if(off==0x30 && wr){
            if(*v&~3u)return MEMTX_ERROR;
            fprintf(stderr,"R5CP9 DEC select=%x time=%"PRId64"\n",(unsigned)*v,now9());
        }
        if(wr && (off==0x1404 || off==0x1504)){
            /* 74e296 START, 74e2a4 BUSY. Keep the arm visible. */
            if(*v>1)return MEMTX_ERROR;
            fprintf(stderr,"R5CP9 DEC lane=%u arm=%u time=%"PRId64"\n",
                    (off>>8)&1,(unsigned)*v,now9());
        }
        if(wr && ((off>=0x1400 && off<0x1600) || off>=0x3000)){
            unsigned k=off&0x1fff;
            /* 25bdb2 loads the lane selector from c97a40 or c97a60.
             * This is unrelated to the other devices' +3004 gate. */
            if(off>=0x3000 && k==0x1004 && *v!=3 && *v!=5 && *v!=7 &&
               *v!=8 && *v!=9)return MEMTX_ERROR;
            if(off>=0x3000 && (k==0x1204 || k==0x1304 || k==0x1604 ||
                              k==0x1a04 || k==0x1e04) && *v>1)return MEMTX_ERROR;
            if(++s->dec_events<=48 || !(s->dec_events&(s->dec_events-1)))
                fprintf(stderr,"R5CP9 DEC off=%x value=%x n=%u time=%"PRId64"\n",
                        off,(unsigned)*v,s->dec_events,now9());
        }
        if(off<0x18 && wr){
            /* 74da0c paired gates and 74db16 paired release. */
            if(off&4)x[-1]&=~*v;
            else *x|=*v;
            return MEMTX_OK;
        }
        if(off>=0x1800 && off<0x2000){
            unsigned k=off&255,i=(off-0x1800)>>8;
            if(n!=4)return MEMTX_ERROR;
            if(k==0x14){
                if(!wr){*v=now9()<s->iif_until[i];return MEMTX_OK;}
                if(*v!=1 || now9()<s->iif_until[i])return MEMTX_ERROR;
                /* +74df90: latch H/V for this ingress only. Starts
                 * at the stopped sentinel, no pixels clocked yet. */
                s->iif_until[i]=now9()+28;
                x[1]=0x3fff3fff;
                return MEMTX_OK;
            }
            if(k==0x18 && wr)return MEMTX_ERROR;
            if(wr && (k==0 || k==0xc || k==0x10)){
                if(k!=0xc && *v>1)return MEMTX_ERROR;
                if(k==0 && !*v){x[3]=0;x[4]=0;}
                if(k==0x10 && (i==2 || i==6) && s->arm){
                    *x=*v;
                    s->arm(s->opaque);
                }
                if(++s->iif_events<=40 || !(s->iif_events&(s->iif_events-1)))
                    fprintf(stderr,"R5CP9 IIF bank=%u off=%x v=%x n=%u time=%"PRId64"\n",
                            i,k,(unsigned)*v,s->iif_events,now9());
            }
        }
        if(wr && off==0x3c)return MEMTX_ERROR;
        if((off>=0x48 && off<=0x54) || off==0x1000 || (off>=0x100c && off<=0x101c)){
            if(++s->sgc_writes<=24)
                fprintf(stderr,"R5CP9 SGC %c off=%x value=%x time=%"PRId64"\n",
                        wr?'W':'R',off,wr?(uint32_t)*v:*x,now9());
            return sgc_access_b(&s->sgc,off,v,n,wr);
        }
    }
    if(!wr){
        *v=extract32(*x,8*(off&3),8*n);
        return MEMTX_OK;
    }
    /* Paired enable/ack stores, e.g. 74bebc/74bebe and 258caa/258cac.
     * Keep pending at reset until a real device event is implemented. */
    if(b==0xf358){
        if(off==0x1500 || off==0x1510){
            if(*v>1)return MEMTX_ERROR;
            if(!*v && off==0x1500)x[4]=0;
            fprintf(stderr,"R5CP9 FOPD ctrl=%x value=%x time=%"PRId64"\n",
                    off,(unsigned)*v,now9());
        }
        if(off>=0x500 && off<0x600){
            /* 74d6c8..74d704: enable, arm, sample START and BUSY.
             * Disabling an idle channel cancels its outstanding arm. */
            unsigned ch=(off-0x500)>>6;
            if((off&63)==0x14){
                if(*v>1)return MEMTX_ERROR;
                if(!*v)x[2]&=~1u;
            }
            if((off&63)==0x1c){
                if(*v!=1 || !(x[-2]&1) || (*x&0x10000))return MEMTX_ERROR;
                unsigned k=++s->fopd_arms[ch];
                if(k<=8 || !(k&(k-1)))
                    fprintf(stderr,"R5CP9 FOPD trigger ch=%u old=%x n=%u time=%"PRId64"\n",
                            ch,*x,k,now9());
            }
        }
        if(off==0x718)x[1]&=~(*v&255);
        else if(off==0x71c)*x|=*v&255;
        else if(off>=0x764 && off<=0x794 && (off&15)==4)*x&=~*v;
        else if(off==0x700 || off==0x708)*x|=*v;
        else if(off==0x704 || off==0x70c)x[-1]&=~*v;
        else *x=*v;
        return MEMTX_OK;
    }
    if((off==0x810 || off==0xa10) && s->pfr)return pfr_start_b(s,off,*v);
    if(b==0xf341 || b==0xf351 || b==0xf382 || b==0xf392 || b==0xf383 ||
       b==0xf393 || (b>=0xf3c1 && b<=0xf3c3)){
        /* Driver enable pairs. The earlier 0x800-only mask suppressed
         * CamHead's 0xfed. Preserve configured bits for each page. */
        if(off>=0x108 && off<=0x124){
            if(off&4)x[-1]&=~*v;
            else *x|=*v;
            return MEMTX_OK;
        }
        if(off>=0x400 && off<=0xb10 && ((off&255)==0 || (off&255)==0x10)){
            if(*v>1)return MEMTX_ERROR;
            if(!(off&255) && !*v)x[4]=0;
            if(++s->pipe_events<=40 || !(s->pipe_events&(s->pipe_events-1)))
                fprintf(stderr,"R5CP9 pipe bank=%x off=%x value=%x n=%u time=%"PRId64"\n",
                        b,off,(unsigned)*v,s->pipe_events,now9());
        }
    }
    if(off==0xab00 || off==0xabe8)*v&=0xff;
    if(off==0xabe4)*v&=1;
    if(b==0xf341 || b==0xf351 || b==0xf361 || b==0xf3c1){
        if(off==0x108 && b==0xf361){*x|=*v&0x800;return MEMTX_OK;}
        if(off==0x10c && b==0xf361){x[-1]&=~(*v&0x800);return MEMTX_OK;}
        if(off==0x5c00)*v&=0x11;
        if(off==0x5d38)*v&=0x10000;
        if((off>=0x7000 && off<0x9000) || (off>=0x5c20 && off<=0x5c2c))*v&=0xffff;
        if(off==0x5c04)*v&=0x31110;
        if(off==0x5ca8)*v&=0x1110000;
    }
    if(b==0xf580){
        if(off==0xd44)return MEMTX_ERROR; /* read only */
        /* Local 11ad8, 11af4, 11b10 and CP 753a50. One nibble per
         * AIF port. Completion at bit zero, W1C, separate IRQ mask. */
        if(off==0 || off==8){
            if(!off)*x&=~*v;
            else *x=*v;
            zpd_irq_b(s);
            return MEMTX_OK;
        }
        if(off==4 || (off>=0x800 && off<=0x824 && off!=0x818)){
            /* ZpdAif::On/Off 753a20,753a80; ZpdPre 753bf0,753c0c. */
            if(off&4)x[-1]&=~*v;
            else *x|=*v;
            return MEMTX_OK;
        }
        if(off==0x904){*x&=~*v;zpd_irq_b(s);return MEMTX_OK;} /* 751318 GIC162 */
        if(off==0x908){ /* 25c438 ack -> 25c444 enable, 7512be unsubscribe */
            if(*x!=*v)
                fprintf(stderr,"R5CP9 ZPD irq mask=%x time=%"PRId64"\n",(unsigned)*v,now9());
            *x=*v;
            zpd_irq_b(s);
            return MEMTX_OK;
        }
        if(off>=0x200 && off<0x380){
            unsigned k=off&127;
            if(k==8){
                if(*v>>31)*x=0;
                return MEMTX_OK;
            }
            if(k==4){ /* 25d28e stop strobe, bit31 is read-only */
                if(*v&(1u<<30)){
                    x[-1]&=~1u;
                    *x&=~(1u<<31);
                    if(off==0x284){
                        ++s->zpd_generation;
                        s->slots[0xc10/4]=0;
                    }
                }
                *v=(*x&0x80000000u)|(*v&1);
            }
            if(!k && (*v&1))
                fprintf(stderr,"R5CP9 ZPD arm port=%u value=%x time=%"PRId64"\n",
                        (off-0x200)/128,(unsigned)*v,now9());
        }
        /* 753c34: retain START until a frame arrives. No synthetic completion. */
        if(off==0xc10){
            if(*v!=1 || !s->slots[0xc00/4])return MEMTX_ERROR;
            fprintf(stderr,"R5CP9 ZPD pre start time=%"PRId64"\n",now9());
            *x=1;
            ++s->zpd_generation;
            if(s->arm)s->arm(s->opaque);
            return MEMTX_OK;
        }
        if(off==0xc00 && !*v){x[4]=0;++s->zpd_generation;s->slots[0x284/4]&=~(1u<<31);}
        if(off==0xe00)*v&=0xff;
        if(off==0xe1c)*v&=0xf000f;
        if(off==0xe18 || off==0xed4)*v&=1;
        if(off==0xec0)*v&=0xffff0001;
        if(off==0xec4)*v&=0x7fff1fff;
    }
    /* 7592c0, 7592f0, 759534. Channel enables, dimensions, config only. */
    if(b==0xf341 || b==0xf351 || b==0xf3c1){
        if(off==0x5000)*v&=0x10001;
        if(off==0x5008)*v&=0x3fff0fff;
        if(off==0x5100)*v&=0x03030000;
    }
    if(b!=0xf348 && off<8)*x&=~*v;
    /* Driver vtables reached via 74be0c. 74bcb8/74bcf4 and 74bd30..
     * 74bde4 use the same paired set/clear strobes with different pages.
     * Do not confuse the 0x2000/0x3000 gate with data channel pages. */
    else if(off==0x100 || off==0x150)*x|=*v;
    else if(off==0x104 || off==0x154)x[-1]&=~*v;
    else if(b!=0xf348 && (off==0x2004 || off==0x3004) && *v){
        fprintf(stderr,"R5CP9 gate unsupported command bank=%x offset=%x value=%x\n",
                b,off,(unsigned)*v);
        return MEMTX_ERROR;
    }
    else *x=*v;
    if(!s->writes++)
        fprintf(stderr,"R5CP9 front bank=%x offset=%x value=%x time=%"PRId64"\n",
                b,off,(unsigned)*v,now9());
    return MEMTX_OK;
}
static MemTxResult front_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{ return front_access_b(o,a,v,n,false); }
static MemTxResult front_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{ return front_access_b(o,a,&v,n,true); }
static const MemoryRegionOps front_ops_b={
    .read_with_attrs=front_read_b,.write_with_attrs=front_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=4},
    .impl={.min_access_size=1,.max_access_size=4}};
/* 76578a uses the ARM STRD at 5f5904 to fill 0x7fe0 bytes with
 * 0xff. Accept doubleword transactions only on this lookup RAM,
 * with QEMU splitting each into two native word accesses. */
static const MemoryRegionOps front_lut_b={
    .read_with_attrs=front_read_b,.write_with_attrs=front_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=8},
    .impl={.min_access_size=1,.max_access_size=4}};
static void r5_front_b(MachineState *m,DeviceState *dist)
{
    static const struct {uint32_t base,length;} banks[]={
        {0xf3480000,0x6000},{0xf5800000,0x1000},{0xf3580400,0x1800},
        {0xf3487000,0x14},{0xf3488000,0x14},{0xf3489000,0x14},{0xf348a000,0x14},
        {0xf3580000,0x400},{0xf3582000,0x480},
        {0xf5808000,0x8000}, /* 25eb6e..25ebb6 pads through the last 32-byte row */
        {0xf3400000,0x100},{0xf3410000,0x848},{0xf3510000,0x848},
        {0xf3820000,0x978},{0xf3920000,0x978},{0xf3c20000,0x978},
        {0xf3830000,0xbbc},{0xf3930000,0xbbc},{0xf3c30000,0xbbc},
        {0xf3c00000,0x10},{0xf3c10000,0x848},
        {0xf3419000,0x6000},{0xf3519000,0x6000},{0xf3c19000,0x6000},
#define R5_SCATTER2(B) {B+0x7000,0x8c},{B+0x8300,0x174},{B+0xc004,0xb0}, \
        {B+0xd700,0x508}
        R5_SCATTER2(0xf3820000),R5_SCATTER2(0xf3920000),R5_SCATTER2(0xf3c20000),
#undef R5_SCATTER2
        /* Leave six pairs exclusively to seed.inc. */
#define R5_SCATTER3(B) {B+0x7000,0x480},{B+0x7488,0x418}, \
        {B+0x8800,0x8d0},{B+0x90d8,0x28},{B+0xa000,0xbe0}, \
        {B+0xabe8,0x2cc},{B+0xaebc,0xce8},{B+0xbbac,0x38},{B+0xbbec,0x64}, \
        {B+0xbd00,0x200},{B+0xd000,0x880}
        R5_SCATTER3(0xf3830000),R5_SCATTER3(0xf3930000),R5_SCATTER3(0xf3c30000),
#undef R5_SCATTER3
        {0xf383df40,4},{0xf393df40,4},{0xf3c3df40,4},
        {0xf3412000,0x1f18},{0xf3512000,0x1f18},{0xf3c12000,0x1f18},
        /* Common pages at 1115490, addressed via d113c8 and b29f98. */
        {0xf3411000,0x500},{0xf3511000,0x500},{0xf3c11000,0x500},
        {0xf3822000,0x480},{0xf3922000,0x480},{0xf3c22000,0x480},
        {0xf3832000,0x500},{0xf3932000,0x500},{0xf3c32000,0x500},
        {0xf3414000,0x2b00},{0xf3514000,0x2b00},{0xf3c14000,0x2b00},
        {0xf3610108,8},{0xf3615c00,0x13c},
        {0xf3a3aad8,0x2c},{0xf3a3abe4,16},
        {0xf3417000,0x800},{0xf3418000,0x800},
        {0xf3517000,0x800},{0xf3518000,0x800},
        {0xf3617000,0x800},{0xf3618000,0x800},
        {0xf3c17000,0x800},{0xf3c18000,0x800},
        {0xf3823000,0x1108},{0xf3833000,0x3108},{0xf3923000,0x1108},{0xf3933000,0x3108},
        {0xf3c23000,0x1108},{0xf3c33000,0x3108},
        {0xf3c80000,0x400}
    };
    for(unsigned i=0;i<G_N_ELEMENTS(banks);i++){
        FrontB *s=g_malloc0(sizeof(*s)+banks[i].length);
        s->base=banks[i].base;
        if(s->base==0xf3480000)capture_iif_b=s;
        if(s->base==0xf5800000)capture_zpd_b=s;
        if(s->base==0xf3c3a000)l2_ydet_c=s;
        if(s->base>=0xf3c10000 && s->base<0xf3c40000){
            unsigned stage=(s->base>>16)-0xf3c1;
            if(!(s->base&65535))pig_ctrl_b[stage]=s;
            if((s->base&65535)==(stage?0x2000:0x1000))pig_ports_b[stage]=s;
        }
        s->length=banks[i].length;
        /* 1115c40..1115ca8: four read ports, five write ports.
         * Keep the control area at 400 separate from the AIFs. */
        if(s->base==0xf3580000)s->ports=0x0f;
        if(s->base==0xf3582000)s->ports=0x1f;
        /* 523bca..523be2 install R0=81 W0=82 W1=83 on slots 0,2,3.
         * b2a0e4 and b2a0e8 reach the final two descriptor words. */
        if(s->base==0xf3c80000){s->ports=0x0d;tdl_ports_b=s;}
        if(((s->base&65535)==0x1000 || (s->base&65535)==0x2000) &&
           (s->length==0x500 || s->length==0x480)){
            switch(s->base>>16){
            case 0xf341:case 0xf351:case 0xf3c1:
                /* 7592da calls 25a008 on both local CAM_ZIT ports.
                 * Ports 2-5 are addressed by the global AIF table. */
                s->ports=0x3f;break;
            case 0xf382:case 0xf392:s->ports=0x1f;break;
            case 0xf3c2:s->ports=0x11;break;
            case 0xf383:case 0xf393:case 0xf3c3:s->ports=0x2f;break;
            }
        }
        if(s->base==0xf3480000){
            s->sgc.reg=s->slots;
            s->sgc.irq=qdev_get_gpio_in(dist,48-32);
            s->sgc.edge=timer_new_ns(QEMU_CLOCK_VIRTUAL,sgc_edge_b,&s->sgc);
        }
        if(s->base==0xf3830000 || s->base==0xf3930000 || s->base==0xf3c30000)
            s->pfr=timer_new_ns(QEMU_CLOCK_VIRTUAL,pfr_idle_b,s);
        memory_region_init_io(&s->bar,OBJECT(m),
            s->base==0xf5808000?&front_lut_b:&front_ops_b,s,"r5-front",banks[i].length);
        memory_region_add_subregion(get_system_memory(),s->base,&s->bar);
    }
}
