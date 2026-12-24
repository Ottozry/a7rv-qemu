# α7R V 虚拟相机 · v0.6

在 Windows 与 WSL 中通过定制 QEMU 运行 ILCE-7RM5 4.00 的原厂内核与相机应用。v0.6 重点测试实时取景、曝光交互和应用版本切换。

[发布页](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.6) · [源码包](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.6/a7rv-qemu-v0.6.zip) · [取景实录](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.6/live.webm) · [操作手册](R5_lab/phase4/peer/v0.6.md) · [验收记录](checks.json) · [阶段计划](R5_lab/ROADMAP.md)

![原厂应用与虚拟取景窗口](window.png)

## 可以验证什么

| 场景 | 本机结果 |
| --- | --- |
| 实时取景 | 94 秒内显示 2,183 帧，平均 23.22 fps，CRC 错误为 0 |
| M 档曝光 | 固定 ISO 100、1/125 秒，F4 改为 F5.6 后场景变暗，原厂 M.M. 显示 −1.0 |
| 镜像和存档 | 三种兼容输入格式，原厂 → 社区应用 → 原厂后恢复曝光设置 |
| 机身交互 | 保留四拨轮、快门触点、单点拖动、关机保存和冷启动。附带 [v0.5 操作说明](R5_lab/phase4/peer/v0.5.md) |

原厂屏显与虚拟成像层可分开查看。协处理器目前由有限模型模拟，尚无实际对焦、照片写卡或录像。Hearts-Ace 4.83 是兼容应用版本，所有配置共用 4.00 内核。测试未使用实体摄像头。详见[更新说明](docs/releases/v0.6.md)。

## 获取和运行

- 下载 Release 附件或克隆仓库。用 PowerShell 执行 `Get-FileHash .\a7rv-qemu-v0.6.zip -Algorithm SHA256`，与同页的 SHA256SUMS.txt 对照。校验值仅适用于同名附件。
- 无需启动相机即可在解压后打开 `R5_lab/phase4/peer/proof/v6/index.html`，查看 35 张画面、实录与测试数据。窗口计数和测试端采样独立，frames.tsv 记录 2,181 次采样。
- 运行依赖自备的同级 `固件解包_A7R5_4.00`、Windows Python（PyQt5、NumPy、Pillow、OpenCV）、A7RV-Research WSL、QEMU 11.1.2 构建树和已生成的 v5.cpio、配套清单、qemu-r5-v6 与 cp-observer.so。虚拟板构建还依赖本机固定版本的参考解码头文件。尚未验证在全新电脑上从零构建。
- 在配齐依赖的工作区运行 `& '.\R5_lab\启动 A7R V v0.6.cmd' --check`，通过后双击启动，选择原厂 4.00。完成首设后按 H 进入取景。只导入可信的本地兼容构建。

## 开发与版本

```sh
git clone https://github.com/Ottozry/a7rv-qemu.git
cd a7rv-qemu
git switch dev
git diff v0.6..dev --stat
```

日常开发使用 dev，验收后合入 main 并打标签。[v0.5 发布页](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.5) 保留原版源码和测试快照。

包内排除了原厂固件、启动镜像、编译产物、原始日志、个人设置及第三方工具安装目录。第三方代码保留原文件声明和随附许可。项目使用ChatGPT制作，仅用于个人测试和调试，参考项目包括 [α7C II QEMU](https://github.com/chocotan/a7c2-qemu)。
