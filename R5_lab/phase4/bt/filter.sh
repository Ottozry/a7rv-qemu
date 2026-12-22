# Optional separate guest test only. Do not manually launch a second filter from normal startup.
r5_filter_check() {
    [ -S /tmp_bt/btprop ] || return 1
    [ -n "$r5_hci_uart" ] && [ -c "$r5_hci_uart" ] || return 2
    [ -L /dev/ttyAMA3 ] && [ "$(busybox readlink /dev/ttyAMA3)" = "$r5_hci_uart" ] || return 3
    if busybox pidof wcnssfilter.elf >/dev/null; then return 4; fi
    echo R5_WCNSS_BEGIN
    /usr/bin/wcnssfilter.elf >/tmp/r5-wcnss.log 2>&1 &
    r5_filter_pid=$!
    busybox sleep 2
    if [ -d /proc/$r5_filter_pid ]; then
        echo "R5_WCNSS_SPAWN pid=$r5_filter_pid"
        busybox grep '^State:' /proc/$r5_filter_pid/status
    else
        wait "$r5_filter_pid"
        echo "R5_WCNSS_EXIT rc=$?"
    fi
    for node in btprop bt_sock wcnssfilter_ctrl; do
        if [ -S "/tmp_bt/$node" ]; then
            echo "R5_BT_SOCKET $node=1"
        else
            echo "R5_BT_SOCKET $node=0"
        fi
    done
    echo R5_WCNSS_END
}
r5_filter_check || echo "R5_WCNSS_SKIPPED rc=$?"
