# Add to an observation point in the disposable RAM guest.
if [ -r /tmp/r5-hci.log ]; then
    echo R5_HCI_SAMPLE
    # Show status fields only, do not log packet contents.
    busybox grep 'VHCI op=' /tmp/r5-hci.log | busybox sed 's/ params=.*//' | busybox sed -n '1,8p'
    busybox grep 'VHCI fatal\|VHCI exit' /tmp/r5-hci.log | busybox sed 's/ read=.*//' | busybox sed -n '1,3p'
    if [ -n "$r5_hci_pid" ] && [ -d "/proc/$r5_hci_pid" ]; then echo R5_HCI_ALIVE; fi
    if [ -S /tmp_bt/bt_sock ]; then echo R5_WCNSS_SOCKET_OBSERVED; fi
fi
