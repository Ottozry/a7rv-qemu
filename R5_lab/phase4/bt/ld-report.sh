# Only initializations reported by the stock dynamic linker in bootin's process tree.
for file in /tmp/r5-ld.*; do
    [ -f "$file" ] || continue
    busybox grep -E 'calling init: .*lib(hardware|bluetoothdefault|bt-vendor|InfraBluetoothCore|BTUtils|InfraBluetoothLowEnergy)\.so' "$file" | busybox sed 's/^/R5_LOADER_INIT /'
done
