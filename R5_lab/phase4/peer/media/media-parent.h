/* Match the job created by the unmodified /sbin/initrc/setup_rootfs
 * once the read-only ext2 root has replaced the initial root. */
static int r5_proc(int pid,const char *name,char *buf,int extent)
{
    char p[96];
    int len=snprintf(p,sizeof(p),"/proc/%d/%s",pid,name);
    if(len<1||len>=(int)sizeof(p))return 0;
    int f=open(p,O_RDONLY|O_CLOEXEC);
    if(f<0)return 0;
    int got=read(f,buf,extent-1);
    close(f);
    if(got<=0)return 0;
    buf[got]=0;
    return got;
}
static int r5_images_parent(void)
{
    static const char stage2[]="/bin/busybox\0sh\0/sbin/init2";
    static const char chain[]="/bin/ash\0-c\0busybox umount /initrd; freeramdisk /dev/ram0; /sbin/init2;";
    char b[1024],first[256];
    int p=getppid();
    int n=r5_proc(1,"cmdline",first,sizeof(first));
    if(n<=0 || r5_proc(p,"cmdline",b,sizeof(b))!=sizeof(stage2)||memcmp(b,stage2,sizeof(stage2)))return 0;
    if(p!=1 && (n!=sizeof(chain)||memcmp(first,chain,sizeof(chain))||
       !r5_proc(p,"status",b,sizeof(b))||!strstr(b,"\nPPid:\t1\n"))){
        for(int i=0;i<n;i++)if(first[i]==0)first[i]=' ';
        printf("R5_ANCHOR other=%s size=%d\n",first,n);
        return 0;
    }
    int f=open("/proc/mounts",O_RDONLY|O_CLOEXEC);
    if(f<0)return 0;
    char mounts[8192];
    int got=read(f,mounts,sizeof(mounts)-1);
    close(f);
    if(got<=0)return 0;
    mounts[got]=0;
    if(!strstr(mounts," / ext2 ro,")||!strstr(mounts," /usr ext2 ro,")||
        !strstr(mounts," /cp vfat ro,")||!strstr(mounts," /system vfat ro,"))return 0;
    printf("R5_IMAGE_CHAIN init2=%d caller=%d media=ro\n",p,getpid());
    return 1;
}
#define R5_CALLER_OK() r5_images_parent()
