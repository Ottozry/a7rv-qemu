/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional, append inside ap-watch.c probes[] after display sites.
 * Read-only 4.00 AppFw instructions. Use existing event() logging.
 * At *_model W1 is the input. At *_sequence W0 is the signed request
 * just read by the OEM constructor. W1 is the byte source at tv_pack
 * and av_pack. iso_pack only confirms the 4029 packaging path.
 */
    /* Entry 2774ff8 straddles a TB page. W1 is still intact at +8. */
    {0x2775000,4,"tv_model",{0xa90153f3,0x910203b3,0xa9046bf9,0xaa0003f9}},
    {0x2675328,4,"av_model",{0xa9b87bfd,0x910003fd,0xa90153f3,0x910183b3}},
    {0x3191724,2,"tv_sequence",{0xb9001a60,0x97dc4986}},
    {0x3191668,2,"av_sequence",{0xb9002e60,0x97dc565c}},
    {0x34ab894,4,"tv_execute",{0xa9bc7bfd,0x910003fd,0xb9401401,0xb9001ba1}},
    {0x3562014,2,"tv_pack",{0x3900a3a1,0x34000080}},
    {0x355bccc,2,"av_pack",{0x3900a3a1,0x34000140}},
    {0x35626e8,4,"iso_pack",{0x52880522,0xb90033e1,0x790047a2,0xb9403801}},
    /* 3003 creates a synchronous transport call at +35654cc.
     * A match at exit proves return, not the success code or an image.
     */
    {0x3565490,4,"req3003_call",{0x52860060,0xb9003fa1,0x9100a3a1,0x790077a0}},
    {0x35654d0,3,"req3003_exit",{0xb94033a0,0x71403c1f,0x1a9f07e0}},
