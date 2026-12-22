# A standalone HAL test in a separate process BEFORE bootin. No state is injected.
echo R5_PREFLIGHT_BEGIN
/simulation/hal-stock --init --lazy
echo "R5_STOCK_INIT_EXIT rc=$?"
echo R5_PREFLIGHT_END
[ -L /dev/ttyAMA3 ] && [ "$(busybox readlink /dev/ttyAMA3)" = "$r5_hci_uart" ] || fail link
r5_old_tty=$r5_hci_uart
