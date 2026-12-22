# Intercept only the completion of the stock root mount, preserving
# both the arguments and its return status. The two-stage Sony script
# will itself pivot from the temporary ext2 root to the firmware root.
busybox() {
    if [ "$*" = 'mount -a -T /sbin/initrc/fstab.root' ]; then
        /bin/busybox "$@" || fail rootfs_mount
        /bin/busybox grep -q ' /rootfs ext2 ro,' /proc/mounts || fail rootfs_check
        echo R5_FACTORY_ROOT
        /bin/busybox mount -o bind /nmnt /rootfs/nmnt || fail real_board
        /bin/busybox mount -o bind /rootfs/sbin/initrc /rootfs/nmnt/sony || fail vendor2
        for n in fstab fstab.ext insmod_drv2 setup_console; do
            /bin/busybox mount -o bind /nmnt/board/$n /rootfs/sbin/initrc/$n || fail "$n"
        done
        /bin/busybox cat /proc/mounts
        /bin/busybox umount -l /sbin/initrc/insmod_drv1 || fail early_bind
        /bin/busybox umount -l /nmnt/first || fail first_mount
        /bin/busybox umount -l /nmnt || fail release
        echo R5_BEFORE_PIVOT
    else
        /bin/busybox "$@"
    fi
}
