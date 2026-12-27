/* Optional read-only serialisation trace. Append inside probes[] if
 * at least three slots remain in both hits[] and matched[]. No extra
 * callbacks or guest writes. event() reports SP, W23, X25 and X26.
 * W23 = remote destination, X25 = input message, X26 = byte length.
 * 35589cc locks appFw+89bccb8, 3558a2c unlocks after reply when needed.
 */
    {0x35589c0,4,"infra_enter",{0x9002a320,0x9132e000,0xf9003ba0,0x978a8f02}},
    {0x35589d0,3,"infra_locked",{0xaa1303e1,0x2a1703e0,0x9786097a}},
    {0x3558a30,2,"infra_exit",{0x91002280,0x97ed98df}},
