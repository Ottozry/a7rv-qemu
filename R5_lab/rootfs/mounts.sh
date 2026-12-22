# All trees are inside the disposable guest. No host volumes.
for d in /setting /usr /tmp /system /lens /cp /cert /log; do
    busybox mount -o bind "$d" "$d" || fail "$d"
done
busybox mount -o bind /tmp /etc || fail mount_etc
busybox mount -o bind /tmp /var || fail mount_var
busybox mount -t tmpfs tmpfs /tmp_bt || fail mount_bt
busybox cat /proc/mounts
echo R5_IN_MEMORY_VOLUMES
