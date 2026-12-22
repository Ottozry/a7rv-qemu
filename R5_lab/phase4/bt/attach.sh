# Only for an isolated, disposable QEMU guest. Source or append after /tmp_bt setup.
r5_hci_attach() {
    [ -x /simulation/virtual-hci ] && [ -x /simulation/hci-check ] || return 10
    busybox grep -q ' /dev/pts devpts ' /proc/mounts || return 11
    if [ -e /dev/ttyAMA3 ] || [ -L /dev/ttyAMA3 ]; then
        echo R5_HCI_REFUSE_EXISTING_UART
        return 12
    fi
    [ -c /dev/ptmx ] || return 13
    [ ! -e /tmp/r5-hci.port ] || return 14
    /simulation/virtual-hci --virtual-rom >/tmp/r5-hci.port 2>/tmp/r5-hci.log &
    r5_hci_pid=$!
    echo "$r5_hci_pid" > /tmp/r5-hci.pid
    for tick in 1 2 3 4 5; do
        [ -s /tmp/r5-hci.port ] && break
        busybox sleep 1
    done
    [ -s /tmp/r5-hci.port ] || { busybox sed -n '1,2p' /tmp/r5-hci.log; return 15; }
    IFS= read -r r5_hci_uart < /tmp/r5-hci.port || return 16
    case "$r5_hci_uart" in /dev/pts/[0-9]|/dev/pts/[0-9][0-9]) ;; *) return 17;; esac
    [ -c "$r5_hci_uart" ] || return 19
    /simulation/hci-check "$r5_hci_uart" "$r5_hci_pid" || { echo "R5_HCI_CHECK_FAILED rc=$?"; return 20; }
    busybox ln -s "$r5_hci_uart" /dev/ttyAMA3 || return 21
    echo "R5_HCI_ATTACHED pid=$r5_hci_pid path=$r5_hci_uart"
    return 0
}
r5_hci_attach || { r5_status=$?; echo "R5_HCI_SETUP_FAIL rc=$r5_status"; }
