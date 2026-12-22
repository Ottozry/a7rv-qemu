/* For the original-init RAM board only. Prove the caller's lineage in
 * the isolated guest and keep the same cold-boot and disk checks. */
static int r5_parent_file(int pid,const char *file,char *out,size_t n)
{
    char path[80];
    int a=snprintf(path,sizeof(path),"/proc/%d/%s",pid,file);
    if(a<=0 || a>=(int)sizeof(path))return -1;
    int fd=open(path,O_RDONLY|O_CLOEXEC);
    if(fd<0)return -1;
    ssize_t got=read(fd,out,n-1);
    close(fd);
    if(got<1)return -1;
    out[got]=0;
    return (int)got;
}
static int r5_init_args(int pid,const char *expect,int len)
{
    char data[128];
    int n=r5_parent_file(pid,"cmdline",data,sizeof(data));
    if(n!=len || memcmp(data,expect,len)){
        printf("R5_UNEXPECTED_INIT pid=%d n=%d prefix=%s\n",pid,n,n>0?data:"");
        return 0;
    }
    return 1;
}
static int r5_vendor_parent(void)
{
    static const char first[]="/bin/busybox\0sh\0/sbin/init";
    static const char second[]="/bin/busybox\0sh\0/sbin/init2";
    char data[1024];
    int pid=getppid();
    if(pid<=1 || !r5_init_args(1,first,sizeof(first)) ||
       !r5_init_args(pid,second,sizeof(second)) ||
       r5_parent_file(pid,"status",data,sizeof(data))<1 ||
       !strstr(data,"\nPPid:\t1\n"))return 0;
    printf("R5_INIT_CHAIN first=/sbin/init pid=1 second=/sbin/init2 pid=%d caller=%d\n",
           pid,getpid());
    return 1;
}
#define R5_CALLER_OK() r5_vendor_parent()
