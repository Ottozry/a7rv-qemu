/* SPDX-License-Identifier: GPL-2.0-only
 * Passive scalar observation in the isolated ARM guest only.
 * The private queue is in the CP model, outside the guest address space. */
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <stdatomic.h>
static uint32_t *observations;
static int observe_init(void)
{
    const char *s=getenv("R5_VIEW_FD");
    struct stat st;
    if(!s || atoi(s)<3 || fstat(atoi(s),&st) || st.st_size!=0x400000 ||
       !S_ISREG(st.st_mode) || st.st_nlink)return 0;
    observations=mmap(NULL,0x10000,PROT_READ|PROT_WRITE,MAP_SHARED,atoi(s),0x300000);
    return observations!=MAP_FAILED;
}
static void observed_dial(unsigned k,uint32_t item,uint32_t step,uint32_t wheel)
{
    uint32_t *q=observations;
    uint32_t w=__atomic_load_n(q,__ATOMIC_RELAXED);
    if(w-__atomic_load_n(q+1,__ATOMIC_ACQUIRE)>=256){q[2]++;return;}
    uint32_t *p=q+64+4*(w%256);
    p[0]=k;p[1]=item;p[2]=step;p[3]=wheel;
    __atomic_store_n(q,w+1,__ATOMIC_RELEASE);
}
/* Only the one-byte public shooting preferences in the allowlist above. */
static void observed_setting(FILE *out,uint32_t key,struct qemu_plugin_register *reg,GByteArray *b)
{
    if(!reg||!b)return;
    uint64_t addr;
    g_byte_array_set_size(b,0);
    if(!qemu_plugin_read_register(reg,b)||b->len!=8)return;
    memcpy(&addr,b->data,8);
    if(addr<0x10000||addr>=UINT64_C(0x8000000000))return;
    g_byte_array_set_size(b,0);
    if(!qemu_plugin_read_memory_vaddr(addr,b,1)||b->len!=1)return;
    fprintf(out,"AP_PREFERENCE key=%x value=%u\n",key,b->data[0]);
    if(key!=0x2cf0050)observed_dial(20,key,b->data[0],0);
}
static void observed_status(FILE *out,const char *kind,struct qemu_plugin_register *reg,GByteArray *b)
{
    if(!reg||!b)return;
    uint64_t addr;
    g_byte_array_set_size(b,0);
    if(!qemu_plugin_read_register(reg,b)||b->len!=8)return;
    memcpy(&addr,b->data,8);
    if(addr<0x10000||addr>=UINT64_C(0x8000000000)-16)return;
    g_byte_array_set_size(b,0);
    unsigned n=strcmp(kind,"200e")==0?16:12;
    if(!qemu_plugin_read_memory_vaddr(addr,b,n)||b->len!=n)return;
    uint32_t v[4]={0};memcpy(v,b->data,n);
    if((v[0]&0xff)!=6||(v[0]>>16)!=strtoul(kind,NULL,16))return;
    if(!strcmp(kind,"201d"))
        fprintf(out,"AP_NOTIFY op=%s arg=%d extra=%u\n",kind,(int8_t)(v[2]>>16),v[2]>>24);
    else fprintf(out,"AP_NOTIFY op=%s arg=%u extra=%u\n",kind,
                 v[2]&65535,strcmp(kind,"200e")==0?v[3]:0);
    __atomic_fetch_add(observations+3,1,__ATOMIC_RELAXED);
}
