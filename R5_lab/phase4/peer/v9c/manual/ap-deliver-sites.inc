/* Passive 4.00 AppFw observations. Include after ap-notice-sites.inc.
 * ex_*_post X0 is the original queued object, ex_*_done X20 the
 * dispatched object after its original model calls. No extra reads.
 * Direct 1a6 and normal 26 use the same consumer: match object identity.
 */
    {0x35552f8,1,"ex_tv_post",{0x97e33eaf}},
    {0x3555354,1,"ex_av_post",{0x97e33e98}},
    {0x3556a40,1,"ex_iso_post",{0x97e338dd}},
    {0x3556a4c,1,"ex_iso_drop",{0x97e33722}},
    {0x3557da4,1,"ex_meter_post",{0x97e33404}},
    {0x2e337a0,4,"ex_tv_take",{0xaa1303e0,0x97dc3ca3,0x91001280,0x9103c3a1}},
    {0x25c0a14,4,"ex_tv_data",{0xa90307a0,0xb9406fa2,0xa9410680,0xa90407a0}},
    {0x2e337e8,2,"ex_tv_done",{0xaa1303e0,0x97dc3c95}},
    {0x2e4a8f0,2,"ex_av_done",{0xaa1303e0,0x97dbe053}},
    {0x2e33790,1,"ex_iso_index",{0x97dfc739}},
    {0x2e33794,2,"ex_iso_done",{0xaa1303e0,0x97dc3caa}},
    {0x2e56000,4,"ex_meter_model",{0x8b0a03a0,0x3900001c,0xaa1303e0,0x97f5c838}},
    {0x2e560d0,4,"ex_meter_2",{0x8b1103a0,0xd2936617,0x3900001c,0xaa1303e0}},
    {0x2e561b0,2,"ex_meter_done",{0xaa1a03e0,0x97a686ed}},
