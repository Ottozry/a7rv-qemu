/* Read-only classification of the Rome version query.
   Linux drivers/bluetooth/btqca.h and btqca.c, qca_read_soc_version.
   No controller identity inferred or supplied, no state or response changes. */
#include <stdint.h>
#include <stddef.h>
static int is_rome_version(uint16_t opcode,const uint8_t *params,size_t n) {
    return opcode==0xfc00 && n==1 && params!=NULL && params[0]==0x19;
}
