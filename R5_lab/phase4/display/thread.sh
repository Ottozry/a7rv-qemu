# Passive per-thread liveness snapshot, no reads of task memory or user data.
case "$thread" in
    AppFw|InfraBluetooth*|MPGRM_GPE*|ExternalOSDIF|*Menu*|*LCD*)
        state=?; voluntary=?; preemptions=?; channel=?
        while read -r key value extra; do
            case "$key" in
                State:) state=$value ;;
                voluntary_ctxt_switches:) voluntary=$value ;;
                nonvoluntary_ctxt_switches:) preemptions=$value ;;
            esac
        done < "$task/status"
        if [ -r "$task/wchan" ]; then
            IFS= read -r channel < "$task/wchan"
        fi
        echo "R5_TASK_STATE $thread state=$state voluntary=$voluntary preemptions=$preemptions wait=$channel"
        ;;
esac
