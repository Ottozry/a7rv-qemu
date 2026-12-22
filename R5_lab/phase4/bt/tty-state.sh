# Selective observation. Rootfs and all PTYs in this script are guest-only.
if [ -n "$r5_hci_uart" ]; then
    echo R5_TTY_CHECK
    busybox grep ' /dev/pts devpts ' /proc/mounts
    if [ -L /dev/ttyAMA3 ]; then
        echo "R5_TTY_LINK $(busybox readlink /dev/ttyAMA3)"
    fi
    if [ -c "$r5_hci_uart" ]; then echo R5_PTS_ALIVE; else echo R5_PTS_UNAVAILABLE; fi
    if [ -c /dev/ttyAMA3 ]; then echo R5_UART_ALIVE; else echo R5_UART_UNAVAILABLE; fi
fi
