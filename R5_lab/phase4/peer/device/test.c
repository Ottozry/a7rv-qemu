/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef unsigned char u8;
#define DEVICE_TEST 1
#include "service.h"
#include "../model.h"

static struct response out;
static int send_ctl(u32 who,u32 op){
    u32 req[6]={0,op};
    memset(&out,0,sizeof out);
    return business(&out,who,CAP_CTL,0x803061f1,(const u8 *)req,sizeof req);
}
static void idle_cases(void){
    struct request initial={0x811d6ab7,0x912503d0,4,8,1};
    u32 body[2]={4,0};
    for(u32 t=80;t<82;t++){
        assert(business(&out,t,initial.dst,initial.src,(const u8 *)body,8)==1);
        assert(out.w[0]==4&&!out.w[1]&&out.n==8);
    }
    assert(!business(&out,80,initial.dst,initial.src,(const u8 *)body,7));
    assert(!business(&out,80,initial.dst,0x811d7000,(const u8 *)body,8));
    body[0]=5;
    assert(!business(&out,80,initial.dst,initial.src,(const u8 *)body,8));
    u32 info[5]={0,0xffffffffu,0xccccccccu};
    assert(business(&out,87,initial.dst,initial.src,(const u8 *)info,20)==1);
    assert(out.n==20&&!out.w[0]&&!out.w[1]&&(out.w[2]&65535)==0x400);
    assert(get32((const u8 *)out.w+10)==0x11030080u&&!get32((const u8 *)out.w+14));
    assert(!business(&out,87,initial.dst,initial.src,(const u8 *)info,19));
    info[0]=1;
    assert(!business(&out,87,initial.dst,initial.src,(const u8 *)info,20));
    assert(business(&out,87,initial.dst,initial.src,(const u8 *)info,12)==1);
    assert(out.n==12&&out.w[0]==1&&!out.w[1]&&!out.w[2]);
    struct answer a;
    assert(plan(&initial,&a,1,0)==IDLE_CLOSE && a.src==initial.dst && a.dst==initial.src);
    assert(a.words[0]==4 && !a.words[1] && a.bytes==8);
    assert(plan(&initial,&a,0,0)==IGNORE);
    assert(plan(&initial,&a,1,1)==IGNORE);
    struct request invalid=initial;
    invalid.src=0x811d7000;
    assert(plan(&invalid,&a,1,0)==IGNORE);
    invalid=initial;invalid.cmd=5;
    assert(plan(&invalid,&a,1,0)==IGNORE);
    invalid=initial;invalid.hits=2;
    assert(plan(&invalid,&a,1,0)==IGNORE);
    invalid=initial;invalid.bytes=4;
    assert(plan(&invalid,&a,1,0)==IGNORE);
    invalid=initial;invalid.dst++;
    assert(plan(&invalid,&a,1,0)==IGNORE);
    puts("IDLE_CLOSE_CHECK dynamic=ok reject=7");
}
static void test_table(void){
    u32 body[1024]={CAP_ID_LO,CAP_ID_HI,1,0,1024,1023,1023,1023,0};
    const u8 *p=(const u8 *)body;
    assert(business(&out,33,1,2,p,4)==0);
    assert(send_ctl(33,0x1001)<0);
    assert(send_ctl(33,0x1000)==1&&out.n==16&&out.w[3]==CAP_ID_HI&&out.w[0]==1);
    assert(send_ctl(33,0x1001)==1&&out.n==8&&out.w[1]==0x1001);
    assert(send_ctl(34,0x1002)<0);
    assert(send_ctl(33,0x1003)<0);
    assert(business(&out,34,CAP_DATA,CAP_CLIENT,p,4096)<0);
    assert(business(&out,33,CAP_DATA,CAP_CLIENT+1,p,4096)<0);
    for(u32 n=0;n<4096;n++)assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,n)<0);
    body[5]=1024;
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,4096)<0);
    body[5]=1023;
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,4096)==1);
    assert(out.n==24&&out.w[1]==1023&&out.w[5]==0);
    assert(send_ctl(33,0x1002)==1&&send_ctl(33,0x1003)==1&&!out.n&&camera.ready);
    body[2]=3;body[3]=(1u<<16)|1023;body[5]=2;body[9]=15;body[13]=45;
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,4096)==1);
    assert(camera.table.items[1023][0]==15&&camera.table.items[0][0]==45&&out.w[1]==1023);
    body[3]=(400u<<16);
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,4096)<0);
    body[2]=2;body[3]=0;
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,16)==1&&out.w[0]==1024);
    body[0]++;
    assert(business(&out,33,CAP_DATA,CAP_CLIENT,p,16)<0);
    assert(send_ctl(33,0x1010)<0);
    puts("CAPTURE_TABLE_CHECK size=16404 owner=ok short=4096 wrap=ok state=ok");
}
static void test_display(void){
    u32 a[3]={0x032d200du,0x8001000au,1},h[3]={0x01022500u,0x1000c,0};
    assert(business(&out,73,ADF_QUEUE,0x81cf6117,(const u8 *)a,9)<0);
    assert(business(&out,73,ADF_QUEUE,0x81cf6117,(const u8 *)a,10)==1);
    assert(out.n==12&&!out.w[2]&&monitor.format_set&&monitor.format==1);
    a[2]=2;
    assert(business(&out,73,ADF_QUEUE,0x81cf6117,(const u8 *)a,10)<0&&monitor.format==1);
    a[0]=0x032f200du;
    assert(!business(&out,73,ADF_QUEUE,0x81cf6117,(const u8 *)a,10));
    assert(business(&out,73,HDMI_QUEUE,0x81cf6117,(const u8 *)h,12)==1);
    assert(!monitor.cable&&!monitor.premium&&monitor.premium_set&&out.w[0]==0x81022500);
    puts("DISPLAY_CHECK format=ok premium=ok cable=0 wrong_model_unhandled=1");
    u32 hw[3]={0x016a200d,0x80010008,0};
    assert(business(&out,73,ADF_QUEUE,0x81cf61c7,(const u8 *)hw,8)==1);
    assert(out.n==18&&out.w[2]==(682u<<16|1024)&&out.w[3]==(1536u<<16|2048)&&out.w[4]==259);
    hw[1]++;
    assert(business(&out,73,ADF_QUEUE,0x81cf61c7,(const u8 *)hw,8)<0);
    hw[0]=0x013d200d;hw[1]=0x8001000a;hw[2]=256;
    assert(business(&out,73,ADF_QUEUE,0x81cf61c8,(const u8 *)hw,10)==1);
    assert(out.n==12&&!out.w[2]&&monitor.route==1&&!monitor.device);
    puts("PANEL_CHECK size=18 rgb_dots=2095104/9437184 routing=1");
    const u32 cmd[]={0x118,0x11a,0x159,0x14c},len[]={22,14,10,40};
    for(u32 i=0;i<4;i++){
        u32 words[10]={(cmd[i]<<16)|0x200d,0x80010000u|len[i],7};
        assert(business(&out,73,ADF_QUEUE,0x81cf618d,(const u8 *)words,len[i]-1)<0);
        assert(business(&out,73,ADF_QUEUE,0x81cf618d,(const u8 *)words,len[i])==1);
        if(i==2)assert(!out.n);
        else assert(out.n==12&&out.w[0]==(words[0]|0x10000000u)&&!out.w[2]);
    }
    assert(monitor.output_count==1&&monitor.mask==7&&monitor.layout[0]==7);
    u32 page[170]={0x0147200d,0x80010248,0x02000101};
    page[145]=0x7f000000;
    assert(business(&out,83,ADF_QUEUE,0x81cf61c6,(u8 *)page,680)<0);
    assert(business(&out,83,ADF_QUEUE,0x81cf61c6,(u8 *)page,584)==1);
    assert(out.n==12&&!out.w[2]&&monitor.page147[575]==127);
    for(int i=0;i<2;i++){
        page[0]=i?0x0500200d:0x0429200d;page[1]=0x8001000a;page[2]=i;
        assert(business(&out,83,ADF_QUEUE,0x81cf61c6,(u8 *)page,10)==1&&!out.n);
    }
    assert(monitor.switch500&&!monitor.switch429);
    u32 port[3]={0x01010000,0x1000c,0};
    for(u32 x=0;x<2;x++){
        port[2]=x;
        assert(business(&out,83,PORT_QUEUE,0x81cf61c6,(u8 *)port,12)==1);
        assert(out.n==16&&!out.w[2]&&out.w[3]==x);
    }
    port[0]=0x01092500;
    assert(business(&out,83,HDMI_QUEUE,0x81cf61c6,(u8 *)port,12)==1);
    assert(out.n==12&&monitor.hdmi109==1&&!monitor.cable);
    port[0]=0x0161200d;port[1]=0x8001000a;
    for(u32 x=0;x<=5;x++){
        port[2]=x;
        assert((business(&out,83,ADF_QUEUE,0x81cf61c6,(u8 *)port,10)==1)==(x<5));
    }
    assert(monitor.gamma==4);
}
static int memory(u32 op,u32 h,u32 flags){
    u32 req[10]={op,op==0x20?0x63a:0,h,0xffffffffu,0,flags<<16};
    memset(&out,0,sizeof out);
    assert(business(&out,89,POOL_QUEUE,0x81cf610d,(const u8 *)req,40)==1);
    assert(out.n==40 && (out.w[0]&65535)==(op|0x8000u));
    return (int32_t)out.w[0]>>16;
}
static void test_storage(void){
    u32 req[10]={0x18,0x50b58};
    memset(&out,0,sizeof out);
    assert(business(&out,89,POOL_QUEUE,0x81cf61c4,(u8 *)req,40)==1);
    assert(out.n==40&&out.w[0]==0x8018&&out.w[4]==0x9600000&&!slots[0].live);
    req[1]=0x70817;
    assert(business(&out,89,POOL_QUEUE,0x81cf61c4,(u8 *)req,40)==0);
    req[0]=0x119200d;req[1]=0x8001001c;req[2]=0x101;
    assert(business(&out,89,ADF_QUEUE,0x81cf61c4,(u8 *)req,28)==1);
    assert(out.n==12&&out.w[0]==0x1119200d&&monitor.panel119==257);
    assert(!memory(0x20,0,1));
    u32 first=out.w[3],start=out.w[6];
    assert(out.w[8]==UNIT_SIZE && (first&0x8000u));
    assert(!memory(0x20,0,1)&&out.w[6]==start+UNIT_SIZE&&first!=out.w[3]);
    assert(memory(0x20,0,1)==-1);
    assert(!memory(0x2a,first,0)&&out.w[6]==start);
    assert(!memory(0x21,first,0)&&!memory(0x22,first,0));
    assert(!memory(0x23,first,2)&&memory(0x2a,first,0)==-1);
    assert(!memory(0x20,0,1)&&out.w[3]!=first&&memory(0x21,first,0)==-5);
    puts("POOL_CHECK size=524288 slots=2 stale=ok capacity=ok lifecycle=ok");
}
static void test_image(void){
    u32 msg[]={0x403d0005u,0x80000009u,3,1};
    assert(business(&out,83,IMAGE_AGENT,IMAGE_CLIENT,(u8 *)msg,16)==1);
    assert(out.n==12&&out.w[0]==0x403d0001&&out.w[1]==msg[1]&&out.w[2]==0xf000);
    assert(!business(&out,83,IMAGE_AGENT,IMAGE_CLIENT+1,(u8 *)msg,16));
    msg[0]=0x40370005u;
    assert(!business(&out,83,IMAGE_AGENT,IMAGE_CLIENT,(u8 *)msg,16));
    assert(image_route.mode==3&&image_route.enable==1&&image_route.writes==1);
    puts("IMAGE_CHECK 403d=echo 4037=no_reply");
}
static void test_flow(void){
    u32 src=0x81cf61c4;
    u32 msg[13]={src,0xa0a0a0a0u,0x340001,24,52,0,0x02052001,0x1001c,1};
    assert(business(&out,77,VDF_SERVICE,src,(u8 *)msg,52)==1);
    assert(out.n==36&&out.w[2]==0x240001&&out.w[6]==0x12052001&&!out.w[8]);
    msg[4]--;
    assert(business(&out,77,VDF_SERVICE,src,(u8 *)msg,52)<0);
    assert(!business(&out,77,VDF_SERVICE,src+1,(u8 *)msg,52));
    assert(vdf.writes==1);
    u32 req[3]={0x032e200d,0x8001000a,8};
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)req,10)==1&&monitor.level==8);
    req[0]=0x033d200d;req[1]=0x80010008;
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)req,8)==1&&out.n==24&&!out.w[4]&&!out.w[5]);
    u32 ops[]={0x142,0x15a,0x145,0x11b,0x160,0x165,0x327};
    for(unsigned i=0;i<7;i++){
        u32 len=i==2?24:i==6?40:10;
        u32 v[10]={ops[i]<<16|0x200d,0x80010000u|len,2};
        assert(business(&out,77,ADF_QUEUE,src,(u8 *)v,len)==1&&out.n==(i>=5?12u:0u));
        assert(business(&out,77,ADF_QUEUE,src,(u8 *)v,len-1)<0);
    }
    assert(monitor.out_mode==2&&monitor.sound[0]==2);
    u32 flags[5]={0x0325200du,0x80010008,0x104};
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)flags,8)==1&&out.n==28&&!out.w[6]);
    flags[0]=0x032a200d;flags[1]=0x8001000a;
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)flags,10)==1&&out.n==12&&monitor.beep_option==0x104);
    flags[0]=0x010a2500;flags[1]=0x1000c;flags[2]=0;
    assert(business(&out,77,HDMI_QUEUE,src,(u8 *)flags,12)==1&&out.w[0]==0x810a2500);
    flags[0]=0x0150200d;flags[1]=0x80010014;flags[2]=2;
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)flags,20)==1&&!out.n&&monitor.msg150[0]==2);
    flags[0]=0x01012500;flags[1]=0x10010;flags[2]=0;flags[3]=6;
    assert(business(&out,77,HDMI_QUEUE,src,(u8 *)flags,16)==1&&out.n==12&&out.w[0]==0x81012500);
    assert(!monitor.cable&&monitor.hdmi101[1]==6);
    flags[0]=0x01172500;flags[1]=0x1000c;flags[2]=0x2010201;
    assert(business(&out,77,HDMI_QUEUE,src,(u8 *)flags,12)==1&&out.n==12&&out.w[0]==0x81172500);
    assert(monitor.hdmi117[0]==0x201&&monitor.hdmi117[1]==0x201);
    u32 lev[6]={3};
    assert(business(&out,77,LEVEL_QUEUE,src,(u8 *)lev,24)==1&&monitor.level_enabled&&out.n==24);
    lev[0]=4;
    assert(business(&out,77,LEVEL_QUEUE,src,(u8 *)lev,24)==1&&!monitor.level_enabled);
    lev[1]=1;
    assert(business(&out,77,LEVEL_QUEUE,src,(u8 *)lev,24)<0);
    flags[0]=0x0328200d;flags[1]=0x8001000a;flags[2]=7;
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)flags,10)==1&&monitor.path==7);
    flags[0]=0x0329200d;flags[1]=0x80010010;flags[2]=1;
    assert(business(&out,77,ADF_QUEUE,src,(u8 *)flags,16)==1&&out.w[0]==0x1329200d&&out.n==12);
    msg[2]=0x280001;msg[4]=40;msg[6]=0x20b2001;msg[7]=0x10010;
    assert(business(&out,77,VDF_SERVICE,src,(u8 *)msg,40)==1&&!out.n&&vdf.setting[0]==1);
}
static void test_pins(void){
    u32 src=0x81cf61c4u,dst=0x9284074au;
    u32 pin[16]={src,0xa0a0a0a0u,0x300001,24,48,0,0x1000,0x20018,0,2,1};
    assert(business(&out,7,dst,src,(u8 *)pin,48)==1&&out.n==56&&out.w[12]==dst&&out.w[11]);
    pin[10]=2;
    assert(business(&out,7,dst,src,(u8 *)pin,48)==1&&out.w[10]==2);
    u32 conn[16]={src,0xa0a0a0a0u,0x400001,24,64,0,0x11000,0x20028,0,2,1,dst,0,2,2,dst};
    assert(business(&out,7,dst,src,(u8 *)conn,64)==1&&out.w[6]==0x80011000&&!out.w[12]);
    assert(business(&out,7,dst,src,(u8 *)pin,48)==1&&!out.w[11]);
    conn[14]=3;
    assert(business(&out,7,dst,src,(u8 *)conn,64)<0&&graph.n==2);
    pin[6]=0x21000;
    assert(business(&out,7,dst,src,(u8 *)pin,48)==1&&!graph.pin[0].link&&!graph.pin[1].link);
    assert(graph.queries==3&&graph.connects==1&&graph.disconnects==1);
    pin[6]=0x1000;pin[9]=1;pin[10]=1;
    assert(!business(&out,7,0x805a0048,src,(u8 *)pin,48));
    assert(business(&out,7,0x905a0048,src,(u8 *)pin,48)==1&&out.w[12]==0x905a0048);
    conn[13]=1;conn[14]=1;conn[15]=0x905a0048;
    assert(business(&out,7,dst,src,(u8 *)conn,64)==1&&graph.connects==2);
    assert(graph.pin[0].link==3&&graph.pin[2].link==1);
    puts("GRAPH_CHECK query connect disconnect unknown_peer=refused");
}
int main(void){idle_cases();test_table();test_display();test_storage();test_image();test_flow();test_pins();return 0;}
