# Run in three separate address spaces, with a local PTY and no radio.
for mode in diagnose open init; do
    echo "R5_TRIAL_BEGIN $mode"
    case "$mode" in
        diagnose) /simulation/hal-init --diagnose ;;
        open) /simulation/hal-init ;;
        init) /simulation/hal-init --init ;;
    esac
    rc=$?
    echo "R5_TRIAL_END $mode rc=$rc"
    [ "$mode" != open ] || [ "$rc" = 0 ] || break
done
r5_probe after_trials
echo R5_TEST_END
idle
