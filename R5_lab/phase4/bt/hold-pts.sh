# Keep the owned slave accessible if the guest mounts a second devpts over /dev/pts.
r5_hold_pts() {
    [ -n "$r5_hci_uart" ] && [ -c "$r5_hci_uart" ] || return 1
    [ ! -e /simulation/r5-pts ] || return 2
    busybox mkdir /simulation/r5-pts || return 3
    busybox mount -o bind /dev/pts /simulation/r5-pts || return 4
    number=$(busybox echo "$r5_hci_uart" | busybox sed 's|^/dev/pts/||')
    case "$number" in [0-9]|[0-9][0-9]) ;; *) return 5;; esac
    r5_hci_uart="/simulation/r5-pts/$number"
    [ -c "$r5_hci_uart" ] || return 6
    echo R5_PTS_BIND_OK
}
r5_hold_pts || return 22
