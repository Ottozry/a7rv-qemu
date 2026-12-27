/* Read-only call and return boundaries in 4.00 AppFw. No guest memory
 * reads. Pair each enter/return using the unchanged caller SP, not vCPU.
 * SeqQueueCommon X20 is the original object, X1 is the execute callback.
 * The worker X0 is the child object, X1 is its vtable before the load.
 * The trampoline resolves X1=handler with SP unchanged. The following
 * callback after child_return posts completion separately.
 */
    {0x3255f98,2,"sequence_call",{0xaa1403e0,0xd63f0020}},
    {0x3255fa0,2,"sequence_return",{0x2a1603e0,0x9410f898}},
    {0x34f57cc,2,"child_call",{0xf9400821,0xd63f0020}},
    {0x33cf228,2,"child_callback",{0x8b020060,0xd61f0020}},
    {0x34f57d4,4,"child_return",{0xf9401a60,0xf9400001,0xf9400821,0xd63f0020}},
