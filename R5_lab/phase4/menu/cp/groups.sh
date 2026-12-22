# QEMU guest only. Source alongside the existing six-counter sample.sh.
# All inputs are scalar files in the virtual module's read-only debugfs directory.
r5_cp_read_groups() {
    local c attempt a a2 rec g u b ch obs total i p s d cmd n h lines
    c=/sys/kernel/debug/r5_cp_counts
    if [ ! -r "$c/recorded" ]; then
        echo "R5_CP_GROUPS_UNAVAILABLE $1"
        return 1
    fi
    for attempt in 1 2 3; do
        read a < "$c/accepted" || return 1
        read g < "$c/groups" || return 1
        read u < "$c/ungrouped" || return 1
        read b < "$c/bytes1504" || return 1
        read ch < "$c/channel1504" || return 1
        read obs < "$c/observed1504" || return 1
        [ "$g" -le 32 ] || return 1
        lines=
        total=$u
        i=0
        if [ "$2" = table ]; then
            while [ "$i" -lt "$g" ]; do
                if [ "$i" -lt 10 ]; then p="$c/g0$i"; else p="$c/g$i"; fi
                read s < "$p"s || return 1
                read d < "$p"d || return 1
                read cmd < "$p"c || return 1
                read n < "$p"b || return 1
                read h < "$p"h || return 1
                total=$((total+h))
                lines="$lines
R5_CP_BIN $1 bin=$i src=$s dst=$d cmd=$cmd bytes=$n hits=$h"
                i=$((i+1))
            done
            [ "$total" = "$a" ] || continue
        fi
        read rec < "$c/recorded" || return 1
        read a2 < "$c/accepted" || return 1
        if [ "$a" = "$a2" ] && [ "$a" = "$rec" ] &&
           [ "$obs" -le "$ch" ] && [ "$ch" -le "$b" ] && [ "$b" -le "$a" ]; then
            echo "R5_CP_GROUPS $1 accepted=$a groups=$g ungrouped=$u bytes1504=$b channel1504=$ch observed1504=$obs$lines"
            if [ "$2" = table ]; then
                echo "R5_CP_TABLE_OK $1 accepted=$a groups=$g ungrouped=$u"
            fi
            return 0
        fi
    done
    echo "R5_CP_GROUPS_MOVING $1"
    return 1
}
r5_cp_groups() { r5_cp_read_groups "$1" sample; }
r5_cp_table() { r5_cp_read_groups "$1" table; }
