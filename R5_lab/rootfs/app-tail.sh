# Appended to the standalone probe only for app.cpio. Guest VM only.
echo R5_APP_BEGIN
/bin/busybox mount -t devtmpfs devtmpfs /dev
echo "R5_APP_DEVTMPFS rc=$?"
/bin/busybox mount -t sysfs -o ro sysfs /sys
echo "R5_APP_SYSFS rc=$?"
/bin/busybox ls -ld / /proc /sys /dev /usr /usr/bin/bootin.elf /usr/bin/im.elf /usr/lib/appFw.so
echo "R5_APP_LS rc=$?"
for obj in /usr/bin/bootin.elf /usr/bin/im.elf /usr/lib/appFw.so
do
    echo "R5_APP_LIST $obj"
    /lib/ld-linux-aarch64.so.1 --list "$obj"
    echo "R5_APP_LIST_RESULT $obj rc=$?"
done
/bin/busybox ls -l /dev/uipc
echo "R5_APP_UIPC_LS rc=$?"
echo R5_APP_LIST_DONE

# Keep observing the process tree if bootin waits for a device.
(
    /usr/bin/bootin.elf &
    child=$!
    echo "R5_APP_BOOTIN_PID pid=$child"
    wait "$child"
    echo "R5_APP_BOOTIN_EXIT pid=$child rc=$?"
) &
/bin/busybox sleep 3
echo R5_APP_PROCESSES
/bin/ps -eo pid,ppid,state,comm
echo "R5_APP_PS rc=$?"
for task in /proc/[0-9]*
do
    if [ -L "$task/exe" ]
    then
        /bin/busybox ls -l "$task/exe"
        /bin/busybox sed -n '/^State:/p' "$task/status"
    fi
done
echo R5_APP_SNAPSHOT
idle
