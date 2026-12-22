# Guest only, read these six local aggregate counters and nothing else.
r5_cp_counters() {
    local c attempt s a r f n i r2 n2 a2 s2
    c=/sys/kernel/debug/r5_cp_counts
    if [ ! -r "$c/accepted" ]; then
        echo "R5_CP_COUNT_UNAVAILABLE $1"
        return 1
    fi
    for attempt in 1 2 3; do
        read s < "$c/sync_rejected" || return 1
        read a < "$c/accepted" || return 1
        read r < "$c/released" || return 1
        read f < "$c/faulted" || return 1
        read n < "$c/retained" || return 1
        read i < "$c/inflight" || return 1
        read r2 < "$c/released" || return 1
        read n2 < "$c/retained" || return 1
        read a2 < "$c/accepted" || return 1
        read s2 < "$c/sync_rejected" || return 1
        if [ "$s:$a:$r:$n" = "$s2:$a2:$r2:$n2" ] && [ "$a" -eq "$((r+n+i))" ]; then
            echo "R5_CP_COUNT $1 accepted=$a released=$r retained=$n inflight=$i rejected=$s faulted=$f"
            return 0
        fi
    done
    echo "R5_CP_COUNT_MOVING $1"
    return 1
}
