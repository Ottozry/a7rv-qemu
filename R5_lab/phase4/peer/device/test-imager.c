/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef unsigned char u8;
#define DEVICE_TEST 1
#define R5_IMAGER 1
#define R5_BACKGROUND 1
#define R5_FULL 1
#include "service.h"
#include "area.h"

static void area_test(void){
    struct area_service s=AREA_INITIAL;
    u32 words[3]={~0u,~0u,~0u};
    assert(AREA_SETTING==0x02cf027du);
    assert(!area_observe(&s,-1,0));
    assert(!area_observe(&s,2,0));
    assert(!area_observe(&s,1,3));
    assert(s.last==-1&&s.wanted==-1&&s.value==~0u);
    assert(area_observe(&s,1,1));
    area_encode(&s,words);
    assert(words[0]==0x20540001 && !words[1] && !words[2]);
    area_finish(&s,-1);
    assert(area_observe(&s,1,1)); /* retry */
    area_finish(&s,0);
    assert(!area_observe(&s,1,1));
    assert(!area_observe(&s,1,2));
    assert(area_observe(&s,1,0));
    area_encode(&s,words);
    assert(words[0]==0x20540001 && !words[1] && words[2]==1);
    area_finish(&s,0);
    assert(!area_observe(&s,1,0)&&!area_observe(&s,0,0)&&!area_observe(&s,1,255));
    assert(s.last==1 && s.wanted==1 && s.value==0);
    assert(area_observe(&s,1,2));
    area_encode(&s,words);
    assert(!words[2]);
    area_finish(&s,0);
    assert(!area_observe(&s,1,1)&&!s.last);
    puts("FRAME full/auto -> crop -> full, malformed/retry/dedup OK");
}

int main(void){
    struct response r={0};
    const u32 q=0x810261c8,t=0x803e61ca;
    u32 req[6]={0x3007dd00,0,0,0,0,0};
    assert(business(&r,123,CAM_BACKGROUND,q,(u8*)req,24)==1);
    assert(r.op==0x3007 && r.n==24 && r.w[0]==0x30070001 && !r.w[1] && r.w[2]==0xf000);
    assert(!business(&r,123,CAM_BACKGROUND,q,(u8*)req,23));
    assert(!business(&r,0,CAM_BACKGROUND,q,(u8*)req,24));
    assert(!business(&r,123,CAM_BACKGROUND,q+4096,(u8*)req,24));
    req[0]=0x30067700;
    assert(business(&r,123,CAM_BACKGROUND,q,(u8*)req,24)==1);
    assert(r.op==0x3006 && r.n==24 && r.w[0]==0x30060001 && !r.w[1] && r.w[2]==0xf000);
    assert(!business(&r,123,CAM_BACKGROUND,q,(u8*)req,23));
    req[0]=0x300a0000;
    assert(!business(&r,123,CAM_BACKGROUND,q,(u8*)req,24));
    req[0]=0x30067700;
    req[0]|=5;
    assert(!business(&r,123,CAM_BACKGROUND,q,(u8*)req,24));
    u32 msg[3]={0x0146200d,0x8001000a,1};
    assert(business(&r,123,ADF_QUEUE,0x81cf61cc,(u8*)msg,10)==1);
    assert(r.n==12 && r.w[0]==0x1146200d && r.w[1]==0x1000c && !r.w[2] && monitor.switch146==1);
    msg[2]=2;
    assert(business(&r,123,ADF_QUEUE,0x81cf61cc,(u8*)msg,10)<0 && monitor.switch146==1);
    msg[2]=0;
    assert(business(&r,123,ADF_QUEUE,0x81cf61cc,(u8*)msg,10)==1 && !monitor.switch146);
    u32 query[10]={0x30,0,CP_BACKUP_Q,t,1,1,1,1,3,0};
    for(unsigned idx=0;idx<10;idx++){
        query[idx]^=2;
        assert(!business(&r,123,CP_BACKUP_Q,t,(u8*)query,40));
        query[idx]^=2;
    }
    assert(!business(&r,123,CP_BACKUP_Q,t,(u8*)query,39));
    assert(!business(&r,123,CP_BACKUP_Q,t+1,(u8*)query,40));
    for(int j=3;j>=0;j-=3){
        query[8]=j;
        assert(business(&r,123,CP_BACKUP_Q,t,(u8*)query,40)==1);
        assert(r.n==40 && (int)r.w[1]==-19 && r.w[0]==0x30 && !memcmp(&query[2],&r.w[2],32));
    }
    puts("STAGING 3007/3006/146/30 accept only typed messages, no remote storage");
    area_test();
    return 0;
}
