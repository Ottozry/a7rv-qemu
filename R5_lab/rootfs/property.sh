echo R5_LOCAL_BT_PROPERTY_BEGIN
/usr/bin/startBTCore.sh &
for i in 1 2 3 4; do
    busybox sleep 1
    [ -S /tmp_bt/btprop ] && break
done
busybox ls -l /tmp_bt
busybox pidof btproperty.elf
[ -S /tmp_bt/btprop ] && echo R5_LOCAL_BT_PROPERTY_SOCKET
