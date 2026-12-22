# Read only. All device nodes are inside the isolated guest.
r5_probe() {
    echo "R5_OBSERVE $1"
    for path in /dev/gpio /dev/ttyAMA3 /dev/ptmx /tmp_bt/btprop /tmp_bt/bt_sock /dev/uipc /dev/liro /dev/dmm /dev/fb0 /dev/dri/card0 /tmp_bt/bt_stack.conf /tmp_bt/bt_conf.cnf; do
        if [ -e "$path" ]; then echo "R5_PRESENT $path"; fi
    done
    if [ -r /proc/fb ]; then
        echo R5_FB_LIST
        busybox cat /proc/fb
        echo R5_FB_END
    fi
    for fb in /sys/class/graphics/fb*; do
        [ -d "$fb" ] || continue
        for p in name virtual_size bits_per_pixel stride; do
            if [ -r "$fb/$p" ]; then
                IFS= read -r val < "$fb/$p"
                echo "R5_PANEL $fb $p $val"
            fi
        done
    done
    busybox grep -E '^(liro |grm_ma |sony_virtual_cp_transport )' /proc/modules
    echo "R5_OBS_END $1"
}
r5_probe pre
