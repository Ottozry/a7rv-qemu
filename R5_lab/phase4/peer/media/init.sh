#!/bin/busybox sh
# This is PID 1 in the disposable guest before the factory initial root.
export PATH=/bin:/sbin
export LC_ALL=C
fail() {
    echo "R5_LAB_FAILED media_$1"
    while :; do /bin/busybox sleep 3600; done
}
[ "$$" = 1 ] || exit 2
busybox mount -t devtmpfs devtmpfs /dev || fail dev
busybox mount -t proc proc /proc || fail proc
busybox mount -t sysfs sysfs /sys || fail sys
echo R5_MEDIA_ATTACH
/nmnt/attach || fail "attach_$?"
busybox mount -t ext2 -o ro,noatime /dev/loop1 /stage || fail initrd
busybox mount -o bind /nmnt /stage/nmnt || fail board
busybox mount -o bind /stage/sbin/initrc /stage/nmnt/first || fail vendor1
busybox mount -o bind /nmnt/board/insmod_drv1 /stage/sbin/initrc/insmod_drv1 || fail initrc
busybox cat /proc/mounts
# Boot the actual unmodified ext2 initrd, with only its module list
# routed through the RAM board. Leave the initial archive intact.
busybox umount /sys || fail sys_release
busybox umount /proc || fail proc_release
busybox mount --move /dev /stage/dev || fail dev_move
cd /stage || fail cd
busybox mount --move . / || fail first_root
echo "R5_STOCK_INIT pid=$$"
exec /bin/busybox chroot . /sbin/init
