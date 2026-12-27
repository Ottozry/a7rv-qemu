r5_boot_job=$!
echo "R5_BOOTIN_SPAWN pid=$r5_boot_job"
for delay in 7 8 16; do
    busybox sleep "$delay"
    echo "R5_SAMPLE delay=$delay"
    for pr in /proc/[0-9]*; do
        IFS= read -r app 2>/dev/null < "$pr/comm" || continue
        case "$app" in
        bootin.elf|im.elf) echo "R5_APP_TASK $pr $app";;
        liro*|*SA_*|*sadr*)
            if [ "$delay" = 8 ]; then
                IFS= read -r w < "$pr/wchan"
                echo "R5_AV $pr $app $w"
                case "$w" in osal_rcv_msg_tmo|osal_slp_tsk) ;; *) busybox cat "$pr/stack";; esac
            fi;;
        esac
        [ "$app" = im.elf ] || continue
        IFS= read -r st < "$pr/stat" && echo "R5_IM_STATE $st"
        fw=0
        for task in "$pr"/task/*; do
            IFS= read -r thread 2>/dev/null < "$task/comm" || continue
            IFS= read -r wait 2>/dev/null < "$task/wchan"
            if [ "$delay" != 7 ] || [ "$thread" = AppFw ] || [ "$thread" = im.elf ]; then
                echo "R5_THREAD $thread $wait $task"
                if [ "$thread" = AppFw ]; then
                    fw=1
                    busybox cat "$task/stack" "$task/syscall"
                else
                    IFS= read -r call 2>/dev/null < "$task/syscall" && echo "R5_CALL $call"
                fi
            fi
        done
        [ "$fw" = 1 ] || busybox cat "$pr/stack"
        if [ "$delay" = 8 ]; then
            busybox grep 'r-xp ' "$pr/maps" | busybox sed 's/^/R5_MAP /'
        fi
    done
done
busybox grep -E ' [tT] (osal_(rcv|snd|free)_msg|.*liro.*task)' /proc/kallsyms
busybox grep -E 'PCIeDMAC|liro|ldec|hwtimer|input' /proc/interrupts | busybox sed 's/^/R5_FINAL_IRQ /'
r5_cp_counters final
echo R5_TEST_END
idle
