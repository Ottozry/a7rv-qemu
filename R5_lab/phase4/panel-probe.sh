# One-time driver discovery on a volatile, physically disconnected QEMU virt board.
echo R5_DISPLAY_PREPARE
load_module /kmod/dma330.ko phy_inst_area=0x4102E4000
load_module /usr/kmod/pcieatu.ko
load_module /usr/kmod/icdt.ko
load_module /usr/kmod/liro.ko
r5_probe after_liro
busybox cat /proc/modules
echo R5_TEST_END
idle
