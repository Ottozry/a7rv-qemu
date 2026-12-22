echo R5_INPUT_SAMPLE
busybox grep -E '^(input |udif_input )' /proc/modules
busybox grep -i 'input' /proc/devices
for node in /dev/input /dev/input/* /dev/udif_input /proc/udif/input /proc/input /sys/class/input/*; do
    if [ -e "$node" ]; then echo "R5_INPUT_NODE $node"; fi
done
if [ -r /proc/bus/input/devices ]; then
    busybox grep -E '^(N: Name|H: Handlers)' /proc/bus/input/devices
fi
