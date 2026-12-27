/* Offline FRONT wire check. Independent CRCs from binascii.crc_hqx. */
#include "front-panel.h"
#include <assert.h>
#include <stdio.h>
int main(void){
    FrontPanelC unit={0};
    uint8_t a[128]={[0]=0x21,[126]=0x67,[127]=0xb0};
    uint8_t b[128]={[0]=0x61,[126]=0xd6,[127]=0xbd};
    assert(!front_shift_c(&unit,a,127));
    assert(!front_shift_c(&unit,b,128));
    a[9]=1;
    assert(!front_shift_c(&unit,a,128));a[9]=0;
    assert(front_shift_c(&unit,a,128));
    assert(a[0]==0x20 && a[124]==2 && a[126]==0xf3 && a[127]==0xba);
    assert(a[28]==1 && a[29]==6 && !b[28] && !b[29]);
    assert(front_shift_c(&unit,b,128));
    assert(b[0]==0x60 && b[126]==0xa8 && b[127]==0xfd);
    assert(unit.pairs==1 && unit.halves==2 && unit.invalid==3);
    for(int i=0;i<3;i++){
        uint8_t keys[128]={[0]=0x21,[126]=0x67,[127]=0xb0};
        unit.key="mp "[i];
        assert(front_shift_c(&unit,keys,128));
        assert(keys[28]==(i==0?5:i==1?3:1) && keys[29]==6);
        assert(front_crc_c(keys)==(keys[126]|keys[127]<<8));
    }
    puts("PASS FRONT two valid halves. Rejected short, out-of-order, corrupted frames.");
}
