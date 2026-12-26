/* ILCE-7RM5 4.00 board clock. There is no physical RTC in the VM.
 * AppFw lib_time.cpp and MPR use the same direct OSAL 0x30-byte request.
 * The camera has no access to host time-setting operations. */
static int (*direct8)(U,void*);
int osal_snd_sync_direct(U id,void *packet){
    B *p=packet;
    U len=0;
    if(id==0x0090013du&&port&&p)memcpy(&len,p,4);
    if(len==48&&p[17]==0&&(p[16]==2||p[16]==3)){
        static U calls;
        /* get_date_time +3702e1c/+370336c, libmpr +2c9b10
           +20: calendar, +32: date_time_type, +36: area and DST. */
        int16_t zone=(int16_t)port[3];
        time_t now=(time_t)port[2]+60*zone;
        struct tm t={0};
        if(zone< -720||zone>840||!gmtime_r(&now,&t)||t.tm_year<100||t.tm_year>199)return -1024;
        uint16_t year=t.tm_year+1900;
        memset(p+18,0,30);
        memcpy(p+20,&year,2);
        p[22]=1+t.tm_mon;
        p[23]=t.tm_mday;
        p[24]=t.tm_hour;
        p[25]=t.tm_min;
        p[26]=t.tm_sec;
        p[32]=1;
        memcpy(p+36,&zone,2);
        if(__atomic_fetch_add(&calls,1,__ATOMIC_RELAXED)<4)
            trace("RTC read=%u %04u-%02u-%02u %02u:%02u zone=%d",p[16],year,p[22],p[23],p[24],p[25],zone);
        return 0;
    }
    int (*send)(U,void*)=direct8;
    if(!send)send=dlsym(RTLD_NEXT,"osal_snd_sync_direct");
    return send?send(id,packet):-1024;
}
