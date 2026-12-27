/* SPDX-License-Identifier: GPL-2.0-only
 * Standalone device-level checks with no firmware execution.
 * cc -std=c11 -Wall -Wextra -Werror test-vph.c -o test-vph
 */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
typedef uint64_t hwaddr;
typedef unsigned MemoryRegion;
typedef unsigned MemTxAttrs;
typedef enum { MEMTX_OK, MEMTX_ERROR } MemTxResult;
#define R5_VPH_REG_SELFTEST
#include "vph-regs.inc"

int main(void)
{
    static VphRegsC s;
    uint64_t value=0;
    unsigned count=0,ro=0,negative=0;
    assert(vph_reg_write_c(&s,0,0x12345678,4,0)==MEMTX_OK);
    assert(vph_reg_read_c(&s,0,&value,4,0)==MEMTX_OK && value==0x12345678);
    assert(vph_reg_read_c(&s,4,&value,4,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,0x10,0x11,4,0)==MEMTX_OK);
    assert(vph_reg_write_c(&s,0x10,0x12,4,0)==MEMTX_ERROR);
    assert(vph_reg_read_c(&s,0x10,&value,4,0)==MEMTX_OK && value==0x11);
    assert(vph_reg_write_c(&s,0x14,0,4,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,1,0,4,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,0,0,2,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,0xff00,0,4,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,0,UINT64_C(1)<<32,4,0)==MEMTX_ERROR);
    assert(vph_reg_read_c(&s,UINT64_MAX,&value,4,0)==MEMTX_ERROR);
    for(unsigned i=0x100/4;i<0x10000/4;i++){
        uint64_t mask=vph_mask_at_c(i*4);
        unsigned off=i*4-0x100;
        if(!mask){
            ++negative;
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_ERROR);
            assert(vph_reg_write_c(&s,off,0,4,0)==MEMTX_ERROR);
            continue;
        }
        ++count;
        if(mask>>32){
            ++ro;
            assert(vph_reg_write_c(&s,off,0xffffffffu,4,0)==MEMTX_ERROR);
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_OK && !value);
        }else{
            assert(vph_reg_write_c(&s,off,mask,4,0)==MEMTX_OK);
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_OK && value==mask);
            assert(vph_reg_write_c(&s,off,0,4,0)==MEMTX_OK);
            if(mask!=0xffffffffu)
                assert(vph_reg_write_c(&s,off,~(uint32_t)mask,4,0)==MEMTX_ERROR);
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_OK && !value);
        }
    }
    /* The eight indexed units are independently addressed. */
    assert(vph_reg_write_c(&s,0x1f28,0x2345,4,0)==MEMTX_OK);
    assert(vph_reg_read_c(&s,0x1f28,&value,4,0)==MEMTX_OK && value==0x2345);
    assert(vph_reg_read_c(&s,0x2f28,&value,4,0)==MEMTX_OK && value==0);
    assert(vph_reg_write_c(&s,0x1f04,1,4,0)==MEMTX_ERROR);
    assert(vph_reg_write_c(&s,0x1f0c,1,4,0)==MEMTX_ERROR);
    assert(vph_reg_read_c(&s,0x1f04,&value,4,0)==MEMTX_OK && value==0);
    assert(vph_reg_read_c(&s,0x5118,&value,4,0)==MEMTX_OK && value==0);
    /* ba627a writes three 49-entry arrays through b7ef38/76/b4. Replay
     * the paired RMW sequence with different values for adjacent entries
     * and banks. Neither a fiftieth halfword nor padding can be written. */
    const unsigned lut[]={0x7400,0x7480,0x7c00};
    for(unsigned bank=0;bank<3;bank++){
        unsigned base=lut[bank]-0x100;
        for(unsigned n=0;n<49;n++){
            unsigned off=base+(n&~1u)*2, shift=(n&1u)*16;
            unsigned step=bank*53+n+1;
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_OK);
            assert(value==(n&1u?step-1:0));
            value|=(uint64_t)step<<shift;
            assert(vph_reg_write_c(&s,off,value,4,0)==MEMTX_OK);
        }
        assert(vph_reg_write_c(&s,base+0x60,0x00010000,4,0)==MEMTX_ERROR);
        assert(vph_reg_read_c(&s,base+0x64,&value,4,0)==MEMTX_ERROR);
    }
    for(unsigned bank=0;bank<3;bank++){
        for(unsigned n=0;n<49;n++){
            unsigned off=lut[bank]-0x100+(n&~1u)*2;
            assert(vph_reg_read_c(&s,off,&value,4,0)==MEMTX_OK);
            assert(((value>>((n&1u)*16))&0xffff)==bank*53+n+1);
        }
    }
    assert(count==1034 && ro==34 && negative==15286);
    printf("VPH registers=%u read_only=%u excluded=%u PASS\n",count,ro,negative);
    return 0;
}
