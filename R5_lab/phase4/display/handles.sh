echo R5_DEVICE_HANDLES
busybox ls -l "$pr/fd" 2>/dev/null | busybox sed -n 's|^.* -> \(/dev/[^ ]*\)$|\1|p' | busybox sort -u | busybox grep -E '^/dev/(gpio|dmm|uipc|fb|dri|input|liro|grm|gpe|dma|ttyAMA3|udif|disp|lcd)' | busybox sed 's/^/R5_DEVICE_OPEN /'
echo R5_DEVICE_HANDLES_END
