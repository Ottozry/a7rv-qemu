/* Guest-side interface to a virtual JPEG engine. AppFw's receive path
 * (4.00 +1801794..18017a4) has consumed the contact before releasing it.
 * Always leave the original queue, ownership and key handling unchanged. */
#define INPUT_ID 0x005503e0u
/* 4.00 set_still_jpeg_image_size_seq +2602980 publishes model 051d.
 * +28aaabc returns the property address, not a staging menu value.
 * Read the committed setting at S2, including after reloading a body. */
static U still_size8(volatile U *q){
    if(!port[102])return ~0u;
    const B *ap=(const B*)(((uintptr_t)port[101]<<32)|port[100]);
    const U probe[]={0xb002b2a0,0x912a6000,0x91407000,0x913da000,0xd65f03c0};
    if(memcmp(ap+0x28aaabc,probe,sizeof probe))return ~0u;
    /* Read the stock Haita decision for execute_cap_seq (model 3fff).
       Never override a disabled shutter, including an unset clock. */
    unsigned inhibited=__atomic_load_n(ap+0x83f1d1c,__ATOMIC_ACQUIRE);
    trace("AP clock state=%u shutter_inhibit=%u",*(const U*)(ap+0x7f0dd68),inhibited);
    if(inhibited)return ~1u;
    /* Same committed properties as the inputs to the media converter.
       +3256870..68c4 -> getters +28aa9cc.. +28aaae4. */
    static const U props[]={0x7f1c920,0x7f1cc20,0x7f1c960,0x7f1c988,0x7f1c9b0,0x7f1cae8};
    for(unsigned i=0;i<sizeof props/sizeof *props;i++)
        q[32+i]=__atomic_load_n((const U*)(ap+props[i]),__ATOMIC_ACQUIRE);
    return __atomic_load_n((const U*)(ap+0x7f1ca00),__ATOMIC_ACQUIRE);
}
#include "prefetch.h"
int osal_free_msg(U id,void *m){
    int (*real)(U,void*)=release;
    if(!real)real=dlsym(RTLD_NEXT,"osal_free_msg");
    U code=0,pressed=0;
    if((id&0xfffff000u)==0x81cf6000u&&m&&port&&msgsize&&msgsize(m)==40)
        yc_grant8(id,m,(uintptr_t)__builtin_return_address(0));
#ifdef R5_CARD_TRACE
    if((id&0xfffff000u)==0x80566000u && m && port && msgsize && msgsize(m)>=36){
        const U *u=m;
        trace("SDF reply q=%x size=%u mid=%x status=%x",id,msgsize(m),u[6],u[8]);
    }
#endif
    if(id==INPUT_ID&&m&&port&&msgsize&&msgsize(m)==32){
        U (*src)(void*)=dlsym(RTLD_NEXT,"osal_get_msg_src");
        if(src&&src(m)==INPUT_ID){
            const U *w=m;
            code=w[0];
            pressed=w[2];
        }
    }
    int rc=real(id,m);
    if(rc||!(code==0xa7||code==0x1f1))return rc;
    volatile U *q=port+128;
    if(code==0x1f1){
        q[23]=pressed;
        trace("S1 AP state=%u",pressed);
    }else{
        U seq=q[0],allowed=q[4]&&port[1]&&drive8&&q[23]&&!port[80];
        trace("S2 AP state=%u gate=%u drive=%u pending=%u",pressed,allowed,drive8,seq-q[3]);
        if(pressed&&q[4]){
            U why=!port[1]||!drive8?1:q[3]!=seq?2:!allowed?3:0;
            if(!why){
                q[24]=still_size8(q);
                if(q[24]>2)why=q[24]==~1u?4:5;
            }
            if(why){
                trace("S2 blocked reason=%u",why);
                q[39]=why;
                fence8();
                q[38]++;
                return rc;
            }
            trace("S2 model 051d=%u jh=%u aspect=%u format=%u raw=%u quality=%u slot1=%u",
                  q[24],q[32],q[33],q[34],q[35],q[36],q[37]);
            fence8();
            q[0]=seq+1;
        }
    }
    return rc;
}

static int index_photo(const char *jpg,U n,const char *arw,U raw,U number){
    const char *file=n?jpg:arw;
    if(!mpr)return 20;
    void *map=dlsym(mpr,"_ZN3mpr10g_msidconvE");
    U (*media_id)(void*,B)=dlsym(mpr,"_ZN3mpr8msidconv25GetMediaIDFromDriveLetterEc");
    U (*slot_id)(void*,B)=dlsym(mpr,"_ZN3mpr8msidconv24GetSlotIDFromDriveLetterEc");
    void (*clear)(void*)=dlsym(mpr,"_ZN4sidb10recordInfo5clearEv");
    int (*parse)(U,const char*,void*,int)=dlsym(mpr,"_ZN3mpr9stillplay13getRecordInfoEjPKcPN4sidb10recordInfoEb");
    int (*issue)(U,U*,int)=dlsym(mpr,"_ZN4sidb13IssueUniqueIdEjPjb");
    int (*update)(U,void*,int,int)=dlsym(mpr,"_ZN4sidb6UpdateEjRKNS_10recordInfoEbb");
    int (*flush)(U)=dlsym(mpr,"_ZN4sidb5FlushEj");
    int (*sel)(U,U,void*,int)=dlsym(mpr,"_ZN4sidb6SelectEjjPNS_10recordInfoEb");
    if(!map||!media_id||!slot_id||!clear||!parse||!issue||!update||!flush||!sel)return 21;
    U mid=media_id(map,*file),slot=slot_id(map,*file),uid=~0u;
    if(mid==~0u||slot>3)return 22;
    /* Layout checked against 4.00 libmpr recordInfo::clear, +99628.
       Parse EXIF with Sony's own reader, fill only transport/DCF fields. */
    _Alignas(16) B rec[2048]={0};
    clear(rec);
    char view[264]={0};
    if(!n&&view8(arw,view,1))return 29;
    int rc=parse(slot,n?jpg:view,rec,0);
    trace("sidb parse rc=%d media=%#x slot=%u kind=%u date=%u dir=%u fn=%u",rc,
        mid,slot,rec[0],rec[14]+256*rec[15],rec[24],rec[26]);
    if(rc)return 23;
    U kind=1;
    memcpy(rec,&kind,4);
    if(!(rec[14]|rec[15])&&_ZN3mpr4time6GetLTMEPN9DefStruct9LocalTimeE(rec+12))return 24;
    uint16_t dcf[]={100,number};
    memcpy(rec+0x18,dcf,4);
    rec[0x1c]=1;
    /* An independent image has grouping 0. recordInfo::clear sets 4
       (unknown), for which AppFw +357a69c correctly refuses playback. */
    memset(rec+0x20,0,4);
    /* 4.00 libmpr::ProvisionalRepairDcf +bca44/+bcde0 compares the
       .JPG and .ARW extensions and fills these two independent slots.
       A pair is ONE shutter release with ONE uid. */
    if(n){
        rec[0xc0]=1;
        snprintf((char*)rec+0xc1,262,"%s",jpg);
        memcpy(rec+0x4e8,&n,4);
    }
    if(raw){
        rec[0x1c7]=1;
        snprintf((char*)rec+0x1c8,262,"%s",arw);
        memcpy(rec+0x4f0,&raw,4);
    }
    rc=issue(mid,&uid,1);
    trace("sidb issue rc=%d uid=%#x",rc,uid);
    if(rc||uid==~0u)return 25;
    memcpy(rec+4,&uid,4);
    rc=update(~0u,rec,1,1);
    trace("sidb update rc=%d",rc);
    if(rc)return 26;
    rc=flush(mid);
    trace("sidb flush rc=%d",rc);
    if(rc)return 27;
    clear(rec);
    rc=sel(mid,uid,rec,0);
    trace("sidb select rc=%d uid=%#x jpg=%.72s arw=%.72s",rc,uid,rec+0xc1,rec+0x1c8);
    return rc||(n&&(!rec[0xc0]||strncmp((char*)rec+0xc1,jpg,262)))||
           (raw&&(!rec[0x1c7]||strncmp((char*)rec+0x1c8,arw,262)))?28:0;
}
static B encoded8[UNIT];
/* Fsys uses a 4 KiB allocation unit on this FAT32 virtual card. Write
 * through its handles and verify the exact length and every byte again. */
static int write8(const char *name,U op,U total){
    int (*read8)(uint64_t,void*,int)=dlsym(fsys,"Fsys_Read");
    int (*flush8)(uint64_t)=dlsym(fsys,"Fsys_Flush");
    int (*remove8)(const char*)=dlsym(fsys,"Fsys_Remove");
    if(!read8||!flush8||!remove8)return 3;
    for(U pass=0;pass<2;pass++){
        uint64_t h=0;
        int rc=0;
        if(Fsys_Open(name,&h,pass?1:0xf)){
            if(pass)remove8(name);
            return 6;
        }
        for(U i=0;i<total;){
            U n=total-i;
            if(n>UNIT)n=UNIT;
            if(dma8(op,i,n)){rc=13;break;}
            from_card8(encoded8,3*UNIT,n);
            if(op==6&&((!i&&(encoded8[0]!=255||encoded8[1]!=216))||
                (i+n==total && n>=2 && (encoded8[n-2]!=255||encoded8[n-1]!=217)))){rc=2;break;}
            if(pass){
                if(read8(h,scratch,n)!=(int)n || memcmp(scratch,encoded8,n)){rc=9;break;}
            }else if(Fsys_Write(h,encoded8,n)!=(int)n){rc=7;break;}
            i+=n;
        }
        if(!rc && (pass?read8(h,scratch,1):flush8(h)))rc=8;
        if(Fsys_Close(h)&&!rc)rc=9;
        if(rc){
            remove8(name);
            return rc;
        }
    }
    return 0;
}
static int shoot(U seq,volatile U *q){
    U n=q[7],raw=q[26];
    if(!drive8||!fsys||q[5]||q[6]||(!n&&!raw)||(n&&n<8)||n>32*UNIT||raw>120*UNIT)return 1;
    U space[32]={0};
    if(Fsys_GetFreeSpace(drive8,space)||space[1]<((n+raw+4095)>>12)+64)return 12;
    char name[64],original[64];
    uint64_t h=0;
    snprintf(name,sizeof name,"%c:/DCIM",drive8);
    Fsys_Mkdir(name);
    strcat(name,"/100MSDCF");
    Fsys_Mkdir(name);
    static U number=1;
    for(;number<=9999;number++){
        snprintf(name,sizeof name,"%c:/DCIM/100MSDCF/DSC%05u.JPG",drive8,number);
        int rc=Fsys_Open(name,&h,1);
        if((U)rc==0x80000051u){
            snprintf(original,sizeof original,"%c:/DCIM/100MSDCF/DSC%05u.ARW",drive8,number);
            rc=Fsys_Open(original,&h,1);
            if((U)rc==0x80000051u)break;
        }
        if(rc||Fsys_Close(h))return 4;
    }
    if(number>9999)return 5;
    int rc=0;
    if(n){
        rc=write8(name,6,n);
        if(rc)return rc;
        trace("photo seq=%u file=%s bytes=%u verified=1",seq,name,n);
    }
    if(raw){
        rc=write8(original,7,raw);
        if(rc){
            int (*remove8)(const char*)=dlsym(fsys,"Fsys_Remove");
            if(n&&remove8)remove8(name);
            return rc+40;
        }
        trace("raw seq=%u file=%s bytes=%u verified=1",seq,original,raw);
    }
    q[27]=number;
    rc=index_photo(name,n,original,raw,number);
    number++;
    if(Fsys_FlushVolume(drive8))return 10;
    if(!rc&&snapshot(2))return 11;
    return rc;
}
