# /proc/<tid>/stat fields 14, 15, 39. Only names with no embedded spaces are selected.
case "$thread" in
    AppFw|InfraBluetooth*|MPGRM_GPE*|ExternalOSDIF)
        r5_ticks() {
            [ "$#" -ge 39 ] || return
            echo "R5_TICKS $thread user=${14} system=${15} cpu=${39}"
        }
        IFS= read -r r5_stat < "$task/stat"
        r5_ticks $r5_stat
        ;;
esac
