# Low-overhead snapshots of this VM's stock process names and executable
# mappings only. Don't run periodic debugfs dumps in a desktop session.
for delay in 6 7 10; do
    busybox sleep "$delay"
    echo "R5_SAMPLE delay=$delay"
    for pr in /proc/[0-9]*; do
        IFS= read -r app 2>/dev/null < "$pr/comm" || continue
        case "$app" in
        bootin.elf|im.elf)
            echo "R5_APP_TASK $pr $app"
            if [ "$app" = im.elf ]; then
                busybox grep -E 'r-xp .*/(libObj|libgpe|appFw)\.so$' "$pr/maps" | busybox sed 's/^/R5_MAP /'
                for task in "$pr"/task/*; do
                    IFS= read -r thread 2>/dev/null < "$task/comm" || continue
                    case "$thread" in
                        AppFw|AppBackupDaemon|InfraBluetooth*|ExternalOSDIF|MPGRM_GPE*|CameraBackgroun*)
                            echo "R5_THREAD $thread";;
                    esac
                done
            fi;;
        esac
    done
done
busybox grep -E 'PCIeDMAC|liro|ldec' /proc/interrupts | busybox sed 's/^/R5_FINAL_IRQ /'
r5_cp_counters final
echo R5_TEST_END
idle
