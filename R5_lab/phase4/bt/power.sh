# No adapter passthrough. The binary also checks the guest, PTY owner and interfaces.
busybox ls -l /sys/class/net
/simulation/hal-power --qemu-pty
echo "R5_POWER_EXIT rc=$?"
r5_probe after_power
echo R5_TEST_END
idle
