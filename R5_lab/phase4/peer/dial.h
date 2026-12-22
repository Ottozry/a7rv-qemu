/* SPDX-License-Identifier: GPL-2.0-only
 * Two latched switches on the virtual GPIO bank. No implied P/A/S/M order.
 * Codes and encoded detents from CX89200_UC2.bin, table 0x15d514 rows 0..10.
 * Virtual GPIO 17.18 remains reserved for the stock key.
 * Both selectors are one-hot. The grouped driver reports one value for
 * each change. Off positions are deliberately absent. */
#ifndef R5_MODE_DIAL_H
#define R5_MODE_DIAL_H
struct r5_contact {unsigned char command,pin,position;uint32_t code,group;};
static const struct r5_contact r5_dials[]={
    {'q',10,3,0x71c9,0x20102}, {'i',11,1,0x71c9,0x20102}, {'v',12,2,0x71c9,0x20102},
    {'3',13,3,0x71ca,0x2010a}, {'4',14,4,0x71ca,0x2010a},
    {'2',15,2,0x71ca,0x2010a}, {'1',16,1,0x71ca,0x2010a}, {'5',17,5,0x71ca,0x2010a}
};
enum { r5_dial_count=sizeof r5_dials/sizeof *r5_dials };
static inline int r5_set_dial(uint32_t *contacts,int ch){
    for(unsigned i=0;i<r5_dial_count;i++)if(ch&&r5_dials[i].command==ch){
        uint32_t mask=0;
        for(unsigned j=0;j<r5_dial_count;j++)
            if(r5_dials[i].code==r5_dials[j].code)mask|=1u<<r5_dials[j].pin;
        *contacts=(*contacts&~mask)|(1u<<r5_dials[i].pin);
        return 1;
    }
    return 0;
}
#endif
