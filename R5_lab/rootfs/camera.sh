# Only used by the isolated guest, with volatile / and /usr.
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
export HOME=/ WBSHD=/tmp_wbshd/shared.XXXXXX
export MALLOC_MMAP_THRESHOLD_=131072
busybox mount -t devtmpfs devtmpfs /dev
busybox mount -t sysfs sysfs /sys
busybox mount -t tmpfs tmpfs /tmp_wbshd
busybox mkdir -p /dev/pts
busybox mount -t devpts devpts /dev/pts
busybox mkdir -p /tmp/images /log/qemu /dev/shm
busybox mount -t tmpfs tmpfs /dev/shm
# Software simulation has a single CPU. All task groups share CPU 0.
busybox mkdir -p /dev/cgroup
busybox mount -t cgroup -o cpuset nodev /dev/cgroup || fail cpuset
for set in 0 1 2 3rt 0_1 0_1_2 0_1_2_3rt; do
    d=/dev/cgroup/cpu$set
    busybox mkdir -p "$d"
    echo 0 > "$d/cpuset.mems"
    echo 0 > "$d/cpuset.cpus"
done
echo $ > /dev/cgroup/cpu0_1_2_3rt/tasks
echo R5_SERVICES
load_module()
{
    echo "R5_MODULE $1"
    busybox insmod "$@"
    echo "R5_MODULE_RESULT $1 rc=$?"
}
load_module /kmod/devno.ko
if [ -e /proc/udm/drivers ]; then echo set > /proc/udm/drivers; fi
for name in osal_utm osal_uipc utimer; do load_module /usr/kmod/$name.ko; done
load_module /usr/kmod/backup.ko Backup_load=1 Backup_save=0
load_module /usr/kmod/osal_ulogio.ko ulogio_initfile=/setting/ulogio.bin ulogio_cp_filterfile=/cp/filter.bin
for name in ioexp indctr udate stream stream2; do load_module /usr/kmod/$name.ko; done
load_module /usr/kmod/dmm.ko DmmConfig=/setting/DmmCfg.bin
for name in kikilog upm grm_ma; do load_module /usr/kmod/$name.ko; done
busybox ls -l /dev/uipc /dev/backup /proc/osal/uipc
busybox cat /proc/modules
echo R5_BOOTIN_BEGIN
(
    /usr/bin/bootin.elf &
    job=$!
    echo "R5_BOOTIN_SPAWN pid=$job"
    wait "$job"
    echo "R5_BOOTIN_EXIT rc=$?"
) &
for delay in 1 4 12 18; do
    busybox sleep $delay
    echo "R5_PROCESSES +$delay"
    for pr in /proc/[0-9]*; do
        app=$(busybox readlink "$pr/exe" 2>/dev/null) || continue
        case "$app" in
            /usr/bin/*)
                echo "R5_PROCESS $pr $app"
                busybox cat "$pr/wchan"
                echo
                busybox grep -E 'appFw.so|libIMDB.so|libObj.so' "$pr/maps" 2>/dev/null
                ;;
        esac
    done
done
echo R5_TEST_END
idle
