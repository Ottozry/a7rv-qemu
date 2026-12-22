for delay in 1 4 10 20 25; do
    busybox sleep "$delay"
    echo "R5_SAMPLE delay=$delay"
    for pr in /proc/[0-9]*; do
        IFS= read -r app 2>/dev/null < "$pr/comm" || continue
        case "$app" in
          im.elf|bootin.elf)
            echo "R5_APP_TASK $pr $app"
            while IFS= read -r row; do
                case "$row" in
                  *" r-xp "*"/appFw.so"|*" r-xp "*"/libgpe.so"|*" r-xp "*"/libObj.so"|*" r-xp "*"/libIMDB.so")
                     echo "R5_MAP $row";;
                esac
            done < "$pr/maps"
            if [ "$app" = im.elf ]; then
                for task in "$pr"/task/*; do
                    IFS= read -r thread 2>/dev/null < "$task/comm" || continue
                    case "$thread" in
                        *[Mm]enu*|*App*|*LCD*|*GPE*|*SysMain*|*OSD*|*Dsp*|*Disp*) echo "R5_THREAD $thread";;
                    esac
                done
            fi;;
        esac
    done
done
echo R5_TEST_END
idle
