/* SPDX-License-Identifier: GPL-2.0-only
 * In-guest adapter for two 12-channel ADC units. GPIO17 is a bank of
 * virtual contacts in this specific dummy-virt machine. No file I/O.
 * input.ko +0x00..0xbc: msg[0]=0xfff1, byte[4]=unit, results at +6.
 * The caller holds its synchronous message throughout both requests.
 */
#define R5_ADC_REQUEST 0x00720018U
#define R5_INPUT_SOURCE 0x00410025U
typedef unsigned short r5_u16;
struct r5_sample {u32 cmd; u8 unit,pad; r5_u16 ports[12];u8 spare[10];};
_Static_assert(sizeof(struct r5_sample)==40,"ADC sample layout");

static int r5_adc_sample(struct r5_sample *request,u32 len,u32 owner,u32 contacts)
{
    if(!request||len!=40||owner!=R5_INPUT_SOURCE||request->cmd!=0xfff1||request->unit>1)return 0;
    for(unsigned k=0;k<12;k++)request->ports[k]=1023;
    if(request->unit==0){
        static const r5_u16 ladder[5]={45,182,356,519,686};
        for(unsigned i=0;i<5;i++)if(contacts&(1U<<(i+1)))request->ports[0]=ladder[i];
        if(contacts&(1U<<10))request->ports[11]=128;     /* 3 */
        if(contacts&(1U<<11))request->ports[11]=512;     /* 1 */
        if(contacts&(1U<<12))request->ports[11]=896;     /* 2 */
    } else {
        if(contacts&(1U<<13))request->ports[4]=45;       /* 3 */
        if(contacts&(1U<<14))request->ports[4]=182;      /* 4 */
        if(contacts&(1U<<15))request->ports[4]=356;      /* 2 */
        if(contacts&(1U<<16))request->ports[4]=519;      /* 1 */
        if(contacts&(1U<<17))request->ports[5]=519;      /* 5 */
    }
    return 1;
}
#ifndef R5_ADC_TEST
extern int osal_reg_sync_msg_queue_cb(u32,void **,void (*)(void *,unsigned long),unsigned long);
extern int gpio_get_data_bit(unsigned int,unsigned int,unsigned int *);
static void *adc_queue;
static unsigned adc_seen[2],adc_skip;
static void r5_sample_cb(void *msg,unsigned long service)
{
    struct r5_sample *packet=msg;
    if(!msg||service!=R5_ADC_REQUEST)return;
    u32 size=((const u32 *)msg)[-2],owner=osal_get_msg_src(msg);
    if(size!=40||owner!=R5_INPUT_SOURCE||packet->cmd!=0xfff1||packet->unit>1){
        if(adc_skip++<3)printk("\0016R5_ADC_SKIP source=%x size=%u\n",owner,size);
        return;
    }
    unsigned contacts=0;
    for(unsigned pin=packet->unit?13:1;pin<=(packet->unit?17u:12u);pin++){
        unsigned value=0;
        if(pin>5&&pin<10)continue;
        if(gpio_get_data_bit(17,pin,&value)>=0&&value)contacts|=1u<<pin;
    }
    if(!r5_adc_sample(packet,size,owner,contacts))return;
#ifdef R5_CONTACT_LOG
    if(!packet->unit) {
        static unsigned mask,held,edges;
        u32 keys=contacts&0x3eu;
        if(keys!=mask){
            if(mask && ++edges<=800)
                printk("\0016R5_ADCKEY n=%u mask=%x samples=%u\n",edges,mask,held);
            held=0;
            mask=keys;
        }
        if(keys)++held;
    }
#endif
    if(!adc_seen[packet->unit]++)
        printk("\0016R5_ADC_SAMPLE source=%x unit=%u size=%u dpad=%u lower=%u upper=%u/%u\n",
             owner,packet->unit,size,packet->ports[0],packet->ports[11],packet->ports[4],packet->ports[5]);
}
static void r5_register_adc(void)
{
    int rc=osal_reg_sync_msg_queue_cb(R5_ADC_REQUEST,&adc_queue,r5_sample_cb,R5_ADC_REQUEST);
    printk("\0016R5_ADC_REGISTER id=%x rc=%d\n",R5_ADC_REQUEST,rc);
}
#endif
