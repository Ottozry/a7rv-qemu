/* Empty, sparse FAT devices that live only in the initial in-memory root.
 * No real medium, update partition, host directory or guest command argument.
 * Caller has already checked PID, DT, command line, five RO loop backings.
 * Plain ramfs has no sparse allocation penalty on ftruncate extension.
 */
static int scratch_one(unsigned index, unsigned number, uint64_t length)
{
    char file[48], node[48], label[48];
    snprintf(file,sizeof(file),"/nmnt/scratch/%u.fat",number);
    snprintf(node,sizeof(node),"/dev/loop%u",index);
    snprintf(label,sizeof(label),"/dev/pnflasha%u",number);
    int f=open(file,O_RDWR|O_CLOEXEC|O_NOFOLLOW);
    struct stat st;
    uint8_t boot[512];
    if(f<0||syscall(SYS_fstat,f,&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1||
       (st.st_mode&0777)!=0600||st.st_size<1024||st.st_size>65536||
       read(f,boot,512)!=512||memcmp(boot+3,"R5GUEST ",8)||
       boot[510]!=85||boot[511]!=170||boot[13]!=32||boot[39]!=number)return 16;
    uint16_t small=0;
    uint32_t large=0;
    memcpy(&small,boot+19,2);
    memcpy(&large,boot+32,4);
    if((uint64_t)(small?small:large)*512!=length || (large && small))return 17;
    /* Extend a freshly unpacked template. Never format a block endpoint. */
    if(syscall(SYS_ftruncate,f,(long)length) ||
       syscall(SYS_fstat,f,&st)||(uint64_t)st.st_size!=length)return 18;
    if(access(node,F_OK)!=0){
        int ctrl=open("/dev/loop-control",O_RDWR|O_CLOEXEC|O_NOFOLLOW);
        if(ctrl<0||ioctl(ctrl,LOOP_CTL_ADD,index)!=(int)index)return 19;
        close(ctrl);
    }
    int l=open(node,O_RDWR|O_CLOEXEC|O_NOFOLLOW);
    if(l<0||syscall(SYS_fstat,l,&st)||!S_ISBLK(st.st_mode))return 20;
    if(ioctl(l,LOOP_SET_FD,f)<0)return 21;
    uint64_t size=0;
    int ro=1;
    if(ioctl(l,BLKROGET,&ro)||ro||ioctl(l,BLKGETSIZE64,&size)||size!=length)return 22;
    close(l);
    close(f);
    if(symlink(node,label))return 23;
    printf("R5_SCRATCH number=%u backing=ram bytes=%lu loop=%u ro=0\n",
           number,(unsigned long)size,index);
    return 0;
}
static int scratch_all(void)
{
    static const struct {unsigned no,bytes;} dev[]={
        {2,20971520},{10,12582912},{11,314572800},
        {12,41943040},{18,20971520},{22,68157440},
    };
    for(unsigned i=0;i<sizeof(dev)/sizeof(dev[0]);i++){
        int rc=scratch_one(6+i,dev[i].no,dev[i].bytes);
        if(rc){
            printf("R5_SCRATCH_FAIL number=%u errno=%d rc=%d\n",dev[i].no,errno,rc);
            return rc;
        }
    }
    return 0;
}
