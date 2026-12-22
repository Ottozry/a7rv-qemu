/* AArch64 disposable guest only. No fb reads, writes, mapping, mode changes
   or address output. Only the two standard GET_*SCREENINFO ioctls. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#if !defined(__aarch64__)
#error "Build only for the isolated AArch64 guest."
#endif

static int registered(void) {
    char line[32];
    int fd=open("/sys/class/graphics/fb0/dev",O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    if (fd<0) return 0;
    ssize_t n=read(fd,line,sizeof line);
    close(fd);
    return (n==5 && !memcmp(line,"29:0\n",5)) || (n==4 && !memcmp(line,"29:0",4));
}
static int real_fb(const struct stat *st) {
    return S_ISCHR(st->st_mode) && major(st->st_rdev)==29 && minor(st->st_rdev)==0;
}
static int probe(void) {
    const char *paths[]={"/dev/fb0","/dev/graphics/fb0"};
    for (unsigned i=0;i<2;i++) {
        struct stat st;
        if (syscall(SYS_newfstatat,AT_FDCWD,paths[i],&st,AT_SYMLINK_NOFOLLOW) || !real_fb(&st)) continue;
        int fd=open(paths[i],O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
        if (fd<0) {printf("R5_FB_OPEN path=%s errno=%d\n",paths[i],errno);continue;}
        if (!syscall(SYS_fstat,fd,&st) && real_fb(&st) && registered()) {
            printf("R5_FB_NODE path=%s dev=29:0\n",paths[i]);
            return fd;
        }
        close(fd);
    }
    return -1;
}
static int channel_ok(struct fb_bitfield channel,unsigned bits,uint64_t *seen) {
    if (channel.length==0) return 1;
    if (channel.msb_right || channel.length>bits || channel.offset>bits-channel.length) return 0;
    uint64_t mask=((UINT64_C(1)<<channel.length)-1)<<channel.offset;
    if (mask & *seen) return 0;
    *seen|=mask; return 1;
}
static int metadata_ok(const struct fb_fix_screeninfo *f,const struct fb_var_screeninfo *v) {
    unsigned bits=v->bits_per_pixel;
    if (bits!=16 && bits!=32) return 0;
    if (f->type!=FB_TYPE_PACKED_PIXELS || f->visual!=FB_VISUAL_TRUECOLOR ||
        v->grayscale || v->nonstd || v->rotate || (v->vmode&FB_VMODE_YWRAP)) return 0;
    if (!v->xres || !v->yres || v->xres_virtual<v->xres || v->yres_virtual<v->yres ||
        v->xoffset>v->xres_virtual-v->xres || v->yoffset>v->yres_virtual-v->yres) return 0;
    if ((uint64_t)v->xres_virtual*(bits/8)>f->line_length ||
        (uint64_t)f->line_length*v->yres_virtual>f->smem_len) return 0;
    uint64_t seen=0;
    return v->red.length && v->green.length && v->blue.length &&
        channel_ok(v->red,bits,&seen) && channel_ok(v->green,bits,&seen) &&
        channel_ok(v->blue,bits,&seen) && channel_ok(v->transp,bits,&seen);
}
static int run(int argc,char **argv) {
    (void)argv;
    if (argc!=1 || access("/simulation/panel-check",X_OK)) return 64;
    setvbuf(stdout,NULL,_IONBF,0);
    if (!registered()) { puts("R5_FB_NONE reason=no_sysfs_fb0_29_0"); return 2; }
    int fd=probe();
    if (fd<0) { puts("R5_FB_NONE reason=no_verified_node"); return 3; }
    struct fb_fix_screeninfo f={0};
    struct fb_var_screeninfo v={0};
    if (ioctl(fd,FBIOGET_FSCREENINFO,&f)<0) {
        printf("R5_FB_SKIP fixed_errno=%d\n",errno);close(fd);return 4;
    }
    if (ioctl(fd,FBIOGET_VSCREENINFO,&v)<0) {
        printf("R5_FB_SKIP variable_errno=%d\n",errno);close(fd);return 5;
    }
    close(fd);
    printf("R5_FB_GEOMETRY virtual=%ux%u offset=%u,%u visible=%ux%u stride=%u bpp=%u bytes=%u\n",
           v.xres_virtual,v.yres_virtual,v.xoffset,v.yoffset,v.xres,v.yres,f.line_length,v.bits_per_pixel,f.smem_len);
    printf("R5_FB_CHANNELS offset_length_msbRight R=%u/%u/%u G=%u/%u/%u B=%u/%u/%u A=%u/%u/%u\n",
           v.red.offset,v.red.length,v.red.msb_right,v.green.offset,v.green.length,v.green.msb_right,
           v.blue.offset,v.blue.length,v.blue.msb_right,v.transp.offset,v.transp.length,v.transp.msb_right);
    int supported=metadata_ok(&f,&v);
    printf("R5_FB_METADATA type=%u visual=%u gray=%u nonstd=%u rotate=%u vmode=%u packed_rgb=%d read_pixels=0\n",
           f.type,f.visual,v.grayscale,v.nonstd,v.rotate,v.vmode,supported);
    return supported?0:6;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
