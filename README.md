# α7R V 虚拟相机 · v0.8

在电脑上运行 Sony ILCE-7RM5 的原厂 4.00 Linux 和相机应用。**v0.8 可以从原厂菜单选画质，按快门写入虚拟卡，关机重开后翻看照片，再把 JPEG 和 ARW 导出到电脑。**

项目的长期目标是让原厂固件在虚拟硬件上自主运行。判断进展时，我们追踪谁接受快门、谁决定是否拍摄、谁提交文件。**v0.8 是兼容版**，保留了可重复测试的拍摄流程，其中部分决策和执行仍由电脑端程序负责。

[下载 v0.8](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.8) · [操作手册](R5_lab/phase4/peer/v0.8.md) · [三份模拟 ARW 样片](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.8/a7rv-v0.8-ARW.zip) · [验收数据](checks.json) · [项目目标与判据](R5_lab/ROADMAP.md)

![关机重开后，原厂回放界面显示第 2 张纯 RAW 的内嵌预览](window.png)

> **无需固件即可看结果。** 下载并解压源码 ZIP，用浏览器打开 `R5_lab/phase4/peer/proof/v8/index.html`。菜单、取景、回放截图和 JPEG 可离线查看。ARW 链接下载同一个 ZIP，内含配对、纯 RAW 和返回取景后拍摄的三个文件。运行虚拟机另需自备固件和构建环境。

## 从同一张标板到三档照片

用[同一张生成的测试图](R5_lab/phase4/peer/proof/v8/samples/scene8.png)固定视野和画幅，在机内切换 JPEG 尺寸。下表点击文件名即可查看原图。

| 原厂菜单设置 | 拍摄时取景 | 冷启动后回放 |
| --- | --- | --- |
| ![L 档设置](R5_lab/phase4/peer/proof/v8/menu-L.png) | ![L 档取景](R5_lab/phase4/peer/proof/v8/live-L.png) | ![L 档回放](R5_lab/phase4/peer/proof/v8/play-L.png) |

| 拍摄选择 | 导出结果 | 验证方式 |
| --- | --- | --- |
| JPEG 全画幅 3∶2 | [L 9504 × 6336](R5_lab/phase4/peer/proof/v8/samples/LMS/DSC00001.JPG) · [M 6240 × 4160](R5_lab/phase4/peer/proof/v8/samples/LMS/DSC00002.JPG) · [S 4752 × 3168](R5_lab/phase4/peer/proof/v8/samples/LMS/DSC00003.JPG) | 核对解码尺寸、细节和回放顺序 |
| RAW＋JPEG | 两份文件，一条[回放记录](R5_lab/phase4/peer/proof/v8/play-1-window.png) | 核对同号配对，机内读取 JPEG |
| 纯 RAW | 一份 14 位未压缩 RGGB，影像有效尺寸 9504 × 6336 | 机内读内嵌预览，另用 LibRaw 核对像素 |

主验收共 **5 次拍摄、6 份文件、2 次冷启动回放**。另外用测试卡副本验证切换 DISP、翻页、返回取景和再次拍摄。混合卡测试中 9 次翻页耗时 0.516～0.765 秒，7 次切换显示最长 2.031 秒，未检测到黑屏。[查看逐次计时](R5_lab/phase4/peer/proof/v8-disp/r5_261226_164227_414be7/disp-timing.json)

## 哪些工作由原厂固件完成

```mermaid
flowchart TD
  K["Qt 窗口 · 按键、触摸、拨轮"] --> A["QEMU 主处理器 AP · 原厂 Linux、AppFw 和菜单"]
  A <-->|参数与曝光通知| C["独立 ARM 执行器 · 调用原厂 CP 曝光和绘制代码"]
  K -->|全按 S2| T["宿主观察快门并触发拍摄"]
  A -->|读取拍摄设置| T
  S["测试图或本地图片"] --> I["虚拟传感器与 JPEG / ARW 编码"]
  T --> I
  I --> F["辅助写卡与登记 · 原厂文件系统和媒体索引参与"]
  F --> D["卡 1 · FAT32 虚拟卡"]
  D -->|读取 JPEG 或内嵌预览| P["模拟解码与显示合成"]
  A -->|原厂回放页面和按键处理| P
  D --> E["只读卡器 · 导出原件"]
```

- **原厂执行**涵盖主系统、菜单、按键处理、回放页面及部分文件系统和媒体索引逻辑。
- **辅助执行**沿用 [CP 初始化](R5_lab/phase4/peer/v7/boot.py)得到的状态。四核引导实例退出后，Unicorn 在独立 ARM 环境执行原厂曝光和控件任务。完整协处理器实时系统尚未与主系统持续并行。
- **宿主参与**涵盖部分通信应答、观察快门后读取设置、[触发成像](R5_lab/phase4/peer/v8/engine.py)、[编码](R5_lab/phase4/peer/v8/codec.py)、辅助写卡和登记。当前结果证明照片可保存并读回，原厂任务自主完成整条拍摄流程仍待验证。

## 在已配置的实验机上运行

Windows 端使用 Python、PyQt5、NumPy、Pillow 和 OpenCV，启动脚本默认使用 Anaconda。将有权使用的 `固件解包_A7R5_4.00` 与 `R5_lab` 并列放置，保留原有目录结构。WSL 发行版为 `A7RV-Research`，需要 QEMU 11.1.2 构建树、交叉编译器、Unicorn 2.1.4、前期构建产物及配套依赖。参阅 [AP 板](R5_lab/phase4/peer/gfx/board.py)、[卡和图像设备构建脚本](R5_lab/phase4/peer/v8/build.sh)与[版本清单](R5_lab/phase4/peer/v8/version.json)。

```powershell
& '.\R5_lab\启动 A7R V v0.8.cmd' --check
& '.\R5_lab\启动 A7R V v0.8.cmd'
```

1. 选择「原厂 4.00」。首次运行尝试复制相同镜像下有效的 v0.7 或 v0.6 设置。没有旧机身时按引导完成首设。
2. 按 **F1** 进入照片模式，选择本地图片。按 **M** 进入「拍摄 → 影像质量/记录 → 影像质量设置」，选择卡 1、文件格式和尺寸，确认后按 **H** 返回取景。
3. 按 **J** 全按快门，等写卡完成。**F12** 只保存屏幕截图。按 **P** 回放，左右翻页，向上切换显示。
4. 点 **OFF**，等卡同步并关机，再点 **ON**。重新进入回放核对照片。点击「存储卡 1」可多选导出。

## 当前不足

- 主验收限于原厂 4.00。其他本地应用组合只做启动依赖检查。尚未验证从空白电脑完整构建。源码包不含固件、预编译板、WSL 环境和完整会话日志。存储测试导入时也需要固件目录，完整审计还需本地回放数据。
- 单卡容量 1 GiB。ARW 来自模拟输入，固定使用未压缩格式。视频或摄像头输入仅支持取景尺寸的 JPEG。真实自动对焦、连拍、双卡、压缩 RAW、视频录制及完整原厂 ISP 未纳入验收。
- 详情页切换仍可能超过两秒。写卡期间关机需等待提交和同步。画质、时序和耗电表现不能用于推断真机性能。

## 安全声明

**本项目为独立的个人研究与调试项目，与 Sony 无隶属或官方认证关系。** 仅用于本机离线虚拟环境。仓库不提供原厂固件、解密密钥、可刷写升级包或真机刷写支持。

1. 仅使用自己有权使用的固件、资源和兼容构建。不要把实验镜像、启动脚本或修改后的分区写入实体相机、存储卡或物理磁盘。虚拟机通过测试不代表实体设备可用。
2. 把导入的应用和固件视为可执行代码。摘要和结构校验只能确认文件一致性。请在独立、无敏感数据的低权限环境中运行可信输入，保持虚拟网络关闭，避免映射真实设备。QEMU 和 Unicorn 的隔离能力有限。
3. 默认使用动态标板。选择本地图片或视频时，请避免泄露私人内容。摄像头需主动启用，唤醒不会自动重开。分享截图、存档或调试日志前请检查其中的路径、标识和画面。
4. 先导出照片。更换镜像、恢复出厂或重新构建前，关机并备份 `R5_lab/phase4/peer/bodies/`。仅在确认保存成功后退出。不要把个人存档、原始固件或运行日志提交到 Git。
5. 若发现可能影响主机或设备安全的问题，请优先使用仓库可用的私密报告渠道。公开 Issue 请仅附脱敏的复现条件，不要上传密钥、原厂镜像或个人数据。

## 版本与来源

[首次设置与持久化 v0.5](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.5) → [虚拟取景与模型曝光 v0.6](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.6) → [原厂 CP 曝光和控件 v0.7](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.7) → [拍摄和回放 v0.8](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.8)。稳定版本合入 `main`，日常开发使用 `dev`。后续目标见[开发计划](R5_lab/ROADMAP.md)。

项目使用 ChatGPT 辅助开发，供个人测试和调试。虚拟板设计参考 [chocotan 的 α7C II 项目](https://github.com/chocotan/a7c2-qemu/tree/a372e5ad3b6826a33a1bd9604c45b3d173625217/source/cp-boot/platform)。[上游许可记录](R5_lab/phase4/peer/v6/LICENSE-a7c2.txt) · [社区应用兼容性说明](R5_lab/phase4/peer/community/README.md)。
