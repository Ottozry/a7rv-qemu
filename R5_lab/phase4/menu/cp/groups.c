/* SPDX-License-Identifier: GPL-2.0-only */
/* QEMU guest only. The caller owns lock_word. No allocation, payload copy or replies. */
#define GROUP_LIMIT 32u
static u32 groups;
static u64 ungrouped, bytes1504, observed1504, channel1504, recorded;
static struct group { u32 source, destination, command, bytes; u64 hits; } bins[GROUP_LIMIT];
struct sample { u32 bin; u64 hits; };
static struct sample record_group(u32 source, u32 destination, u32 command, u32 bytes)
{
    u32 i;
    if (bytes == 1504) {
        ++bytes1504;
        if (destination == 0x92b4086fu && command == 0x2300u) {
            ++channel1504;
            if (source == 0x00a1e053u) ++observed1504;
        }
    }
    for (i = 0; i < groups; ++i)
        if (bins[i].source == source && bins[i].destination == destination &&
            bins[i].command == command && bins[i].bytes == bytes)
            break;
    if (i == GROUP_LIMIT) {
        ++ungrouped;
        ++recorded;
        return (struct sample){ GROUP_LIMIT, 0 };
    }
    if (i == groups) {
        bins[i].source = source;
        bins[i].destination = destination;
        bins[i].command = command;
        bins[i].bytes = bytes;
        ++groups;
    }
    u64 hits = ++bins[i].hits;
    ++recorded;
    return (struct sample){ i, hits };
}
