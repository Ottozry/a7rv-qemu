/* Imported scalar debugfs helpers use permanent, naturally-aligned storage. */
    ok &= ok_node(debugfs_create_u32("groups", 0400, dir, &groups));
    ok &= ok_node(debugfs_create_u64("ungrouped", 0400, dir, &ungrouped));
    ok &= ok_node(debugfs_create_u64("bytes1504", 0400, dir, &bytes1504));
    ok &= ok_node(debugfs_create_u64("observed1504", 0400, dir, &observed1504));
    ok &= ok_node(debugfs_create_u64("channel1504", 0400, dir, &channel1504));
    ok &= ok_node(debugfs_create_u64("recorded", 0400, dir, &recorded));
    for (u32 i = 0; i < GROUP_LIMIT; ++i) {
        char name[] = "g00s";
        name[1] += i / 10;
        name[2] += i % 10;
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].source));
        name[3] = 'd';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].destination));
        name[3] = 'c';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].command));
        name[3] = 'b';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].bytes));
        name[3] = 'h';
        ok &= ok_node(debugfs_create_u64(name, 0400, dir, &bins[i].hits));
    }
