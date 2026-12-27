/* Passive AppFw 4.00. Include next to ap-deliver-sites.inc.
 * off_pref/apply W19, off_commit W1, off_upm W21=80924220
 * W25=00920118 W23=seconds. off_ack W0 transport,
 * off_handle X1 nonzero reply, off_done W0 translated return.
 * off_timer_ms is a separate timer; do not mix its indexes with APO1.
 */
    {0x34a7bdc,2,"off_pref",{0xaa1403e0,0x97ffff1a}},
    {0x34a7c24,3,"off_apply",{0x910143b4,0x910103b6,0xaa1603e0}},
    {0x35b1840,2,"off_commit",{0x71002c3f,0x54000468}},
    {0x35ade28,2,"off_upm",{0x29015837,0x9784b931}},
    {0x35ade30,3,"off_ack",{0x7100001f,0xfa400a64,0x2a0003f4}},
    {0x35adef4,2,"off_handle",{0xf9000261,0x17fffffb}},
    {0x35b1888,3,"off_done",{0xb9000260,0xf9400bf3,0xa8c27bfd}},
    {0x35b18e8,2,"off_ignored",{0xb900027f,0x17ffffe8}},
    {0x35ae0d4,3,"off_timer_ms",{0x12807ff3,0xa9025bf5,0x34000382}},
