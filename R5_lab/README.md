# α7R V 虚拟相机

[新版项目首页](../README.md) · [v0.9 环境要求](phase4/peer/proof/v9c/checkpoint-166/REPRODUCE.md) · [原厂双板实验报告](phase4/peer/proof/v9c/checkpoint-166/README.md)

## v0.9 双板取景与曝光

在已经具备原厂输入、光场和配套构建的实验机上，双击 [启动 A7R V v0.9.cmd](<启动 A7R V v0.9.cmd>)。等待英文首设完成。按 5 切 M 档，按 [ 或 ] 操作后左拨轮，M 进出菜单。临时机身只供隔离实验。虚拟卡、成片和回放请使用保留的 v0.8 兼容入口。

无固件时可打开[关键画面](https://ottozry.github.io/a7rv-qemu/v0.9/index.html)。从上一层目录运行公开版复核程序。

## v0.8 兼容版

双击 **[启动 A7R V v0.8.cmd](<启动 A7R V v0.8.cmd>)**，选「原厂 4.00」。第一次运行会复制同一镜像已校验的 v0.7 或 v0.6 机身设置，旧版和测试机身各自独立。没有旧存档时按窗口引导完成原厂首设。

1. 按 **H** 回到取景。点窗口上方的「动态标板」，选本地图片。可直接使用[全尺寸测试图](phase4/peer/proof/v8/samples/scene8.png)。
2. 在机内打开 **MENU → 拍摄 → 影像质量/记录 → 影像质量设置**。选卡 1、JPEG、RAW 或 RAW＋JPEG，选「确定」。建议将 RAW 文件类型设为「未压缩」。JPEG 的 L、M、S 由机内菜单控制。
3. 按 **H** 返回取景，用 **J** 全按快门。等待底部显示写卡完成。**P** 进入原厂回放，左右键翻页，再按 **P** 返回。**F12** 只截取屏幕。
4. 点 **OFF**，等待卡同步和关机完成。再点 **ON** 可重新进入原厂回放。点击底部 **存储卡 1** 可预览、多选并导出 JPEG 与 ARW 原件。

本版通过了原厂 4.00 的五次拍摄、六份原件与两次冷启动回放核对。虚拟传感器、编码、卡设备和回放解码由模拟器提供。ARW 使用 14 位未压缩 RGGB 数据，回放读取其内嵌预览。图像输入为普通图片，输出 ARW 便于调试。视频或摄像头输入只支持取景尺寸的 JPEG。

[使用说明与限制](phase4/peer/v0.8.md)　·　[查看虚拟机界面与样片](https://ottozry.github.io/a7rv-qemu/v0.8/index.html)　·　[纯 RAW 样片](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.8/a7rv-v0.8-ARW.zip)　·　[阶段计划](ROADMAP.md)

![v0.8 重新开机后，原厂界面回放第二张纯 RAW 照片](phase4/peer/proof/v8/play-2-window.png)
