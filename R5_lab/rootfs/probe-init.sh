#!/bin/busybox sh
# Fixed, non-interactive PID 1 for the virtual machine. Do not run on the host.
export PATH=/bin
export LC_ALL=C

idle() {
    while :
    do
        /bin/busybox sleep 3600
    done
}

fail() {
    echo "R5_LAB_FAILED $1"
    idle
}

echo R5_LAB_BEGIN
busybox_version=$(/bin/busybox --help 2>&1 | /bin/busybox sed -n '1p')
echo "R5_LAB_BUSYBOX $busybox_version"
case "$busybox_version" in
    "BusyBox v1.34.1 "*) ;;
    *) fail busybox_version ;;
esac

IFS= read -r build < /version.txt
echo "R5_LAB_ROOTFS $build"
case "$build" in
    31180_08.2025103103) ;;
    *) fail rootfs_version ;;
esac

/bin/busybox mount -o ro -t proc proc /proc || fail mount_proc
IFS= read -r kernel < /proc/version || fail read_proc
echo "R5_LAB_PROC $kernel"
case "$kernel" in
    "Linux version "*) ;;
    *) fail kernel_version ;;
esac

/bin/busybox echo R5_LAB_ECHO_OK || fail echo
echo R5_LAB_READY
idle
