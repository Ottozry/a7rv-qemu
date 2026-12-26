/* The virtual ARW sensor has no Sony private processing blocks. Supply
 * the standard JPEG view from IFD0 to the firmware's still-image reader.
 * Keep sidb and DCIM intact. The derived PRIVATE cache isn't a DCF photo.
 * Regenerate from the ARW on the first read of each boot, never from LCD. */
static U get32le8(const B *p){
    return p[0]|((U)p[1]<<8)|((U)p[2]<<16)|((U)p[3]<<24);
}
static int view_source8(const char *src,char dst[264],U *index){
    const char *prefix=":/DCIM/100MSDCF/DSC";
    if(!src||!drive8||*src!=drive8||strncmp(src+1,prefix,strlen(prefix)))return 1;
    const char *id=src+1+strlen(prefix);
    U number=0;
    for(U i=0;i<5;i++){
        if(id[i]<'0'||id[i]>'9')return 1;
        number=10*number+(id[i]-'0');
    }
    if(!number||number>9999||strcmp(id+5,".ARW"))return 1;
    snprintf(dst,264,"%c:/PRIVATE/R5VIEW/DSC%05u.JPG",*src,number);
    *index=number;
    return 0;
}
static pthread_mutex_t view_lock8=PTHREAD_MUTEX_INITIALIZER;
static B cached8[10000];
static int build_view8(const char *src,const char *dst,U id){
    int (*read8)(uint64_t,void*,int)=dlsym(fsys,"Fsys_Read");
    int (*seek8)(uint64_t,int64_t,U,uint64_t*)=dlsym(fsys,"Fsys_Seek");
    int (*remove8)(const char*)=dlsym(fsys,"Fsys_Remove");
    if(!read8||!seek8||!remove8)return 2;
    B header[4096];
    uint64_t h=0,pos=0;
    if(Fsys_Open(src,&h,1))return 3;
    int rc=4;
    B *jpeg=NULL;
    if(read8(h,header,sizeof header)!=sizeof header||
       memcmp(header,"II*\0\10\0\0\0",8))goto finish;
    U n=header[8]+256*header[9],off=0,len=0,sub=0;
    if(n>64)goto finish;
    for(U i=0;i<n;i++){
        B *e=header+10+12*i;
        if(get32le8(e+4)!=1)continue;
        switch(get32le8(e)){
        case 0x4014a:sub=get32le8(e+8);break;
        case 0x40201:off=get32le8(e+8);break;
        case 0x40202:len=get32le8(e+8);break;
        }
    }
    if(sub!=1024||off<4096||off>=4*UNIT||len<8||len>4*UNIT-off)goto finish;
    jpeg=malloc(len);
    if(!jpeg||seek8(h,off,0,&pos)||pos!=off||read8(h,jpeg,len)!=(int)len||
       jpeg[0]!=255||jpeg[1]!=216||jpeg[len-2]!=255||jpeg[len-1]!=217)goto finish;
    rc=0;
finish:
    if(Fsys_Close(h)&&!rc)rc=5;
    if(!rc){
        char dir[40];
        snprintf(dir,sizeof dir,"%c:/PRIVATE/R5VIEW",*src);
        Fsys_Mkdir(dir);
        /* Names are private to the virtual camera. Reuse a matching view
           without a second write, even after the machine has restarted. */
        if(!Fsys_Open(dst,&h,1)){
            U k=0;
            while(k<len){
                U count=len-k;
                if(count>sizeof header)count=sizeof header;
                if(read8(h,header,count)!=(int)count||memcmp(header,jpeg+k,count))break;
                k+=count;
            }
            int same=k==len&&!read8(h,header,1);
            Fsys_Close(h);
            if(same)goto ready;
            if(remove8(dst)){rc=6;goto ready;}
        }
        if(Fsys_Open(dst,&h,0xf))rc=7;
        else{
            if(Fsys_Write(h,jpeg,len)!=(int)len)rc=8;
            if(Fsys_Close(h))rc=9;
            if(rc)remove8(dst);
        }
    }
ready:
    free(jpeg);
    if(!rc)cached8[id]=1;
    trace("ARW view source=%.64s offset=%u bytes=%u rc=%d",src,rc?0:off,rc?0:len,rc);
    return rc;
}
static int view8(const char *src,char dst[264],int fresh){
    U id=0;
    if(view_source8(src,dst,&id))return 1;
    pthread_mutex_lock(&view_lock8);
    if(fresh)cached8[id]=0;
    int rc=cached8[id]?0:build_view8(src,dst,id);
    pthread_mutex_unlock(&view_lock8);
    return rc;
}
/* mpr::ReadStillImage already resolved its own sidb UID and selected
 * StillType RAW. Only adapt the codec request at the final media boundary.
 * 4.00 play_t fields at +8 and +16, restored for the calling function. */
int _ZN3mpr9stillplay5_playERNS0_6play_tE(B *task){
    MP_FN(_ZN3mpr9stillplay5_playERNS0_6play_tE);
    if(!task||!port||!fsys||get32le8(task+8)!=2)return next(task);
    const char *src;
    memcpy(&src,task+16,sizeof src);
    char file[264]={0};
    int rc=view8(src,file,0);
    if(rc){trace("ARW view unavailable rc=%d",rc);return 2;}
    const char *preview=file;
    U type=1;
    memcpy(task+8,&type,sizeof type);
    memcpy(task+16,&preview,sizeof preview);
    rc=next(task);
    type=2;
    memcpy(task+8,&type,sizeof type);
    memcpy(task+16,&src,sizeof src);
    trace("ARW view playback %.64s rc=%d",src,rc);
    return rc;
}
