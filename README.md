# α7R V 虚拟相机 · v0.5

本项目在 Windows 和 WSL 中用定制 QEMU 运行 ILCE-7RM5 4.00 的原厂内核与相机应用，用于离线测试菜单、设置和机身交互。v0.5 是虚拟机版本。

[v0.5 发布页](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.5) · [下载源码和图册](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.5/a7rv-qemu-v0.5.zip) · [SHA-256 校验](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.5/SHA256SUMS.txt) · [操作手册](R5_lab/phase4/peer/v0.5.md) · [验收数据](checks.json)

![虚拟相机实测窗口](window.png)

## 当前进度

| 模块 | v0.5 本机验收 |
| --- | --- |
| 启动与菜单 | 从原厂内核启动，显示和操作原厂菜单，验证照片、视频、S&Q 与五种曝光模式的 15 种组合 |
| 机身设置 | 完成日期和语言首设后，连续三次冷启动保持 26M，恢复出厂后回到 60M |
| 电源与重启 | 原厂关机请求、备份同步、主机校验及再次开机。手动 OFF/ON 验证 NTSC 与 PAL 双向切换 |
| 拨轮和快门 | 四轮独立正反步进，曝光补偿从 0 到 +0.3 再回到 0，验证半按、全按、释放及半按加拨轮 |
| 单点触摸 | 鼠标点按进入菜单，拖动使列表上移 216 像素 |

本次归档收录 13 次运行的验收摘要与 31 张实测画面。解压后打开 `R5_lab/phase4/peer/proof/v5/index.html` 浏览。原始会话日志与机身存档留在本地，完整证据复核脚本需要这些文件。

## 获取源码和参与开发

`main` 保存已验收的版本，日常开发从 `dev` 开始。完成回归测试后将改动合并到 `main`，在对应提交上打版本标签并发布 GitHub Release。可通过下面的命令查看和切换版本。

```sh
git clone https://github.com/Ottozry/a7rv-qemu.git
cd a7rv-qemu
git switch dev
git diff v0.5..dev --stat
```

要单独复现本版，请在仓库中运行 `git switch --detach v0.5`。请将原厂固件、个人机身设置、运行日志和本机编译产物留在本地。

## 运行条件和下载校验

1. 使用 Release 附件时，下载 `a7rv-qemu-v0.5.zip` 和 `SHA256SUMS.txt`。在 PowerShell 运行 `Get-FileHash .\a7rv-qemu-v0.5.zip -Algorithm SHA256`，对照校验值。GitHub 自动生成的 Source code 压缩包有独立的打包格式。
2. 解压后查看 `R5_lab/phase4/peer/v0.5.md`。窗口控制在 `viewer5.py`，电源与设置在 `camera.py`、`body_store.py` 和 `body.c`，虚拟板与输入设备在 `gfx`、`device` 和 `transport`。
3. 此包供开发和版本备份。运行需要自行准备同级的 `固件解包_A7R5_4.00`、Windows Python 环境（PyQt5、NumPy、Pillow）、专用 WSL 环境、QEMU 11.1.2 构建树和前期生成的启动组件。手册中的构建命令针对已有开发环境，尚未验证空白电脑从零构建。
4. 在配齐依赖的原工程中执行 `& '.\R5_lab\启动 A7R V v0.5.cmd' --check`，通过后再启动。请保留自己的机身备份。

## 已知限制与后续方向

首次开机直接切换制式有过保存失败。先正常关机并重开一次，再按手册操作。当前模拟部分协处理器业务，仍有 PCIe 停顿和 UIPC 超时。没有持续走时的电池时钟、可靠的光圈和快门速度数值回读、实时取景、自动对焦、实际拍照、写卡或录像。

包内排除了原厂固件、启动镜像、编译产物、原始日志、个人设置及第三方工具安装目录。第三方代码保留原文件声明和随附许可。项目使用ChatGPT制作，仅用于个人测试和调试，参考项目包括 [α7C II QEMU](https://github.com/chocotan/a7c2-qemu)。
