/* SPDX-License-Identifier: GPL-2.0-only
 * Called during cold power-on in a disposable guest with Backup_save=0.
 * Only the user-visible APS-C menu selection is accepted. */
#ifndef R5_RECALL_H
#define R5_RECALL_H
static int recall_settings(int (*fetch)(uint32_t,void*,int),
                           int (*store)(uint32_t,uint32_t,const void*)){
    int fd=open("/proc/device-tree/chosen/r5,apsc",O_RDONLY|O_CLOEXEC);
    if(fd<0){
        puts("R5_RECALL factory");
        return 0;
    }
    uint8_t requested[2]={255,255};
    ssize_t n=read(fd,requested,sizeof requested);
    close(fd);
    if(n!=1||requested[0]>2)return 1;
    const uint32_t id=0x02cf027du;
    uint32_t old[8]={0},verified[8]={0},value=requested[0];
    if(fetch(id,old,sizeof old)!=1||old[0]>2)return 2;
    int rc=store(0x2cf,id,&value);
    int width=fetch(id,verified,sizeof verified);
    printf("R5_RECALL reg=%x prior=%u requested=%u read=%u width=%d rc=%d save=0\n",
           id,old[0],value,verified[0],width,rc);
    return rc<0||width!=1||verified[0]!=value;
}
#endif
