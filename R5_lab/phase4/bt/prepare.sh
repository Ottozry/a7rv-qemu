# Config files live in the guest RAM filesystem only.
busybox mkdir -p /data/misc/bluedroid /data/misc/bluetooth /persist/bluetooth /etc/bluetooth
if [ ! -e /tmp_bt/bt_stack.conf ] && [ -r /usr/bin/bt_stack.conf ]; then
    busybox cp /usr/bin/bt_stack.conf /tmp_bt/bt_stack.conf && echo R5_BT_CONFIG_STAGED
fi
for so in libhardware.so libbluetoothdefault.so libbt-vendor.so libInfraBluetoothCore.so; do
    /lib/ld-2.25.so --list "/usr/lib/$so" >/tmp/r5-ldlist 2>&1
    echo "R5_LOADER_LIST $so rc=$?"
    busybox grep 'not found\|cannot open\|error while loading' /tmp/r5-ldlist | busybox sed -n '1,3p'
done
