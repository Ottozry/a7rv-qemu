/* Trace stock media selection and read requests only. */
int _ZN4sidb6SelectEjjPNS_10recordInfoEb(U mid,U uid,B *rec,int mode){
    MP_FN(_ZN4sidb6SelectEjjPNS_10recordInfoEb);
    int rc=next(mid,uid,rec,mode);
    if(rec&&!rc&&(rec[0xc0]||rec[0x1c7])&&mode&&port){
        uintptr_t ap=((uintptr_t)port[101]<<32)|port[100];
        U caller=(uintptr_t)__builtin_return_address(0)-ap;
        trace("playback select media=%#x uid=%#x caller=%#x jpg=%.72s arw=%.72s",mid,uid,caller,rec+0xc1,rec+0x1c8);
    }
    return rc;
}
int _ZN3mpr14ReadStillImageERKNS_21readStillImageInParamE(const U *request){
    MP_FN(_ZN3mpr14ReadStillImageERKNS_21readStillImageInParamE);
    trace("playback ReadStillImage index=%u",request[8]);
    int rc=next(request);
    trace("playback read returns %#x",rc);
    return rc;
}
