/* SPDX-License-Identifier: GPL-2.0-or-later
 * Read-only 4.00 AppFw boot decision sites for pair/ap-watch.c.
 * Generic row after label = x0, x1, lr, sp, x19, x20, x21, x23, x25, x26.
 * 2102f40: x1 != 0 when process_power_on sees an existing shutdown factor.
 * 2102fc4: w0 == power_key_off after 2101b0c. 21038f4: key-off branch.
 * 2101ddc: w20 = factor, w21 = type from shutdown_factor +0/+4.
 * 2101f80: direct request of shutdown screen 316.
 */
    {0x2102f40,2,"boot_factor",{0xaa1503e0,0x97fffb97}},
    {0x2102fc4,3,"boot_key_off",{0x53001c17,0xb0010a40,0x2a1703e5}},
    {0x21038f4,3,"boot_key_path",{0x528001c0,0xb902d3a0,0x52800040}},
    {0x2101ddc,3,"boot_reason",{0xd0010a40,0x2a1603e3,0x2a1503e2}},
    {0x2101f80,2,"boot_shutdown",{0x528062c0,0x14000010}},
