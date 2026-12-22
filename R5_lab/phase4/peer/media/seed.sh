# Run once in the disposable early root. Use the camera's VFAT driver
# for short names, long names and the vendor-specific posix_attr option.
[ "$$" = 1 ] || exit 1
for pair in "2 setting" "10 tmp" "18 lens"; do
    set -- $pair
    n="$1"
    category="$2"
    busybox mount -t vfat -o rw,noatime,posix_attr /dev/pnflasha"$n" /stage || fail "seed_mount_$n"
    busybox cp -R /nmnt/ram/"$category"/* /stage/ || fail "seed_copy_$n"
    case "$n" in
        2) [ -s /stage/Backup.bin ] && [ -s /stage/updater/dat4 ] || fail backup_seed ;;
        10) [ -s /stage/images/Sony_DI_Icons.ttf ] && [ -s /stage/hosts ] || fail fonts_seed ;;
        18) [ -s /stage/lensfile.bin ] || fail lens_seed ;;
        *) fail seed_path ;;
    esac
    busybox umount /stage || fail "seed_release_$n"
    echo "R5_SEED_MEDIA number=$n path=/$category"
done
set --
