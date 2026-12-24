# α7R V 虚拟相机 · v0.7

在电脑上启动 Sony ILCE-7RM5 的 **4.00 原厂 Linux 和相机应用**，通过虚拟按键、拨轮和触摸操作菜单，观察曝光、测光与取景显示怎样联动。项目使用 Windows、WSL、QEMU 和 Unicorn，无需连接实体相机。

**v0.7 的关键进展**是让原厂协处理器代码计算曝光、构造四类通知，并决定快门、光圈和 ISO 的字形、位置与颜色。取景背景仍来自虚拟传感器。当前可以验证交互和通信，尚不能生成可回放的照片。

[下载 v0.7](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.7) · [7 秒取景实录](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.7/live.webm) · [操作手册](R5_lab/phase4/peer/v0.7.md) · [验收数据](checks.json) · [阶段计划](R5_lab/ROADMAP.md)

![原厂应用与虚拟取景窗口，窗口底部主机读数用于调试](window.png)

> **下载前请注意**　Release 提供源码、截图、实录与验收摘要。固件、预编译虚拟板、完整 WSL 环境和测试机身均需自行准备。想先看效果，可直接下载 ZIP 并用浏览器打开 `R5_lab/phase4/peer/proof/v7/index.html`，无需启动虚拟机。

## 技术路径

主处理器（AP）运行原厂应用，协处理器（CP）负责本版验证的曝光和显示任务。两侧通过虚拟设备交换数据。下图虚线表示一次性传递初始化状态，实线表示运行中的数据流。

```mermaid
flowchart TB
  subgraph boot["启动阶段 · 独立 QEMU 虚拟板"]
    B["原厂 CP 固件 · 四核 ARM 初始化"] --> I["核对中断与设备对象"]
  end
  subgraph active["运行阶段"]
    U["Windows Qt · 按键 / 拨轮 / 触摸"] --> A["QEMU 主板 · 原厂 Linux 与相机应用"]
    A -->|拍摄参数与控件布局| M["虚拟 PCIe 与共享信箱"]
    S["虚拟传感器与镜头"] -->|亮度与机械约束| M
    M --> C["Unicorn ARM · 原厂曝光与显示任务"]
    C -->|曝光通知| M
    M -->|应用读取| A
    A -->|菜单、图标、测光标尺| L["虚拟显示设备 · 图层合成"]
    C -->|位图、位置、透明度| L
    S -->|取景背景| L
    L --> W["640 × 480 取景窗口"]
  end
  I -.->|52 KiB 初始化页| C
```

1. **启动两块虚拟板。** AP 板启动原厂系统。独立的 CP 板加载 `cpapp-b.bin`，提供中断控制器、串口和近似定时器。确认四核均收到中断，并多次观察到四核进入等待循环。[启动代码](R5_lab/phase4/peer/v7/boot.py)
2. **接续原厂任务。** 从 CP 板保留已初始化的设备对象和地址表，结束四核引导。随后在有指令数与时间限制的 ARM 环境中运行同一份固件的指定任务。完整 CP 实时系统没有常驻。[执行环境](R5_lab/phase4/peer/v7/core.py) · [曝光任务](R5_lab/phase4/peer/v7/native.py)
3. **验证应用是否真的读取。** CP 构造光圈、快门、ISO、测光四类通知。虚拟设备负责传输和变化过滤，独立观察器核对 AP 读取结果。v0.7 不会在该任务失败后改用 v0.6 的曝光计算。[通信适配](R5_lab/phase4/peer/v7/native_ae.h) · [读取观察器](R5_lab/phase4/peer/device/dial-observer.c)
4. **合成画面。** AP 提供菜单、图标、选框和 M.M. 测光读数。CP 控件从本地原厂资源选择字形，提交绘制命令。虚拟显示设备把两层与模拟场景合成。窗口底部的主机调试读数不进入 F12 截图。[数字绘制](R5_lab/phase4/peer/v7/widgets.py) · [成像模型](R5_lab/phase4/peer/v6/sensor.h)

## 一次拨轮操作如何影响画面

在 M 档固定 ISO 100，先把光圈从 F4 收至 F5.6，再将快门从 1/125 调至 1/60 秒。重点看屏幕下方的 **M.M.**，它由原厂 AP 绘制。

| 初始 · 1/125、F4 | 收一档光圈 · 1/125、F5.6 | 延长曝光 · 1/60、F5.6 |
| --- | --- | --- |
| ![初始测光为零](R5_lab/phase4/peer/proof/v7/start.png) | ![光圈收小后测光为负一档](R5_lab/phase4/peer/proof/v7/iris.png) | ![快门调慢后测光回到零](R5_lab/phase4/peer/proof/v7/time.png) |
| M.M. ±0.0 | M.M. −1.0 | M.M. ±0.0 |

```mermaid
sequenceDiagram
  participant U as 操作者
  participant A as 原厂 AP
  participant V as 虚拟设备
  participant C as 原厂 CP 任务
  U->>A: 在 M 档转动前拨轮
  A->>V: 更新控件与曝光请求
  V->>C: 传递拨轮位置、场景亮度与约束
  C->>V: 计算曝光并构造通知
  V->>A: 投递发生变化的通知
  A->>V: 更新 M.M. 与控件状态
  V->>C: 请求快门、光圈、ISO 字形
  C->>V: 返回位图绘制命令
  V->>U: 显示合成画面
```

**对照实验**　用同一份应用和相同输入，保持四核初始化，只停用原厂曝光任务。下方只看 AP 图层，刻意去掉取景背景与 CP 数字。两张图的光圈框都已选中，右侧 M.M. 读数却不同。

| 启用原厂曝光任务 | 停用原厂曝光任务 |
| --- | --- |
| ![启用时 AP 测光为负一档](R5_lab/phase4/peer/proof/v7/iris-ap.png) | ![停用时 AP 测光保持零](R5_lab/phase4/peer/proof/v7/iris-disabled.png) |
| 应用读取曝光通知，M.M. 变为 −1.0 | 未观察到相应读取，M.M. 保持 ±0.0 |

## 验收结果

| 核对项目 | 封版实测 | 如何解读 |
| --- | --- | --- |
| 原厂曝光路径 | 9 次正常会话，100 次任务，112 条曝光通知逐条匹配 AP 读取 | 共 130 条通知，另 18 条为其他业务 |
| 控件显示 | 核对 1,111 条绘制命令，7 帧中 21,742 个不透明字形像素差异为零 | 半透明边缘未计入像素统计，位图另验 CRC |
| 重复性 | 两次独立引导各运行 562 组有效输入 | 曝光报文与绘制数据的摘要分别一致 |
| 实时取景 | 94 秒显示 2,267 帧，平均 24.12 fps，CRC 错误为 0 | 本机 Qt 窗口统计，不能推算真机性能 |
| 休眠唤醒 | 快速待机 0.375 秒，原厂休眠后两次唤醒分别为 42.58 和 38.08 秒 | 前者恢复暂停会话，后者保存后冷启动 |
| 镜像切换 | 原厂 → 社区画幅修正版 → 原厂，恢复 M 档曝光和长时取景 | 同一 4.00 内核，各应用镜像独立存档 |

[验证逻辑](R5_lab/phase4/peer/v7/evidence.py) · [窗口采样](R5_lab/phase4/peer/proof/v7/frames1.tsv) · [导入测试](R5_lab/phase4/peer/proof/v7/imports.json) · [版本摘要](R5_lab/phase4/peer/v7/version.json)

## 如何使用

### 只查看结果

下载 [v0.7 源码与图册](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.7/a7rv-qemu-v0.7.zip) 和 [SHA256SUMS.txt](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.7/SHA256SUMS.txt)。用 PowerShell 的 `Get-FileHash .\a7rv-qemu-v0.7.zip -Algorithm SHA256` 对照同名附件。GitHub 自动生成的 Source code 压缩包采用不同的封装，校验值不通用。

### 在已配置的实验机上运行

- Windows 端使用 Python、PyQt5、NumPy、Pillow、OpenCV。启动脚本默认查找 `C:\ProgramData\anaconda3`。
- 在仓库根目录下并列放置 `R5_lab` 与自行准备的 `固件解包_A7R5_4.00`。保留原厂目录结构，包含 AP 内核、应用分区、CP 程序和图形资源。
- WSL 环境名为 `A7RV-Research`。依赖 QEMU 11.1.2 构建树、Unicorn 2.1.4、前期的 `build/v5.cpio` 和配套清单、`out/qemu-r5-v7`、`out/qemu-r5-cp7` 与 `out/cp-observer.so`。构建还使用固定版本的参考解码头文件。详见 [AP 板构建](R5_lab/phase4/peer/gfx/board.py) 和 [CP 板构建](R5_lab/phase4/peer/v7/cpboard.py)。
- 从空白电脑仅凭本仓库完整构建的流程尚未验证。原始会话日志、预设测试机身和第三方安装目录未发布，依赖它们的复测脚本需在完整实验环境运行。

```powershell
& '.\R5_lab\启动 A7R V v0.7.cmd' --check
& '.\R5_lab\启动 A7R V v0.7.cmd'
```

选择「原厂 4.00」。首次使用会尝试复制同一镜像下通过校验的 v0.6 设置，此后两版独立保存。无存档时可手动完成首设。快捷首设会在虚拟机内确认隐私提示并使用默认地区和日期。

| 操作 | 按键或入口 |
| --- | --- |
| 返回取景、打开菜单、打开 Fn | 半按 H、M、F |
| 切换 M 档并调节曝光 | 数字 5，Q/W 调光圈，A/S 调快门，方向键 → 选择 ISO |
| 拆分图层 | 取景源菜单可隐藏 CP 数字，或仅显示 AP 层 |
| 快速待机、自动休眠、手动关机 | 快速待机默认关闭。休眠后按 H 或轻触 LCD 唤醒。手动 OFF 后须点 ON |
| 保存屏幕 | F12 保存 LCD 截图。全按 J 只传递快门触点 |

## 当前不足

- 四核初始化后接续执行指定任务，尚未让完整 CP 实时系统与 AP 持续并行。镜头状态、消息适配、传感器和最终图层合成仍依赖软件模型。
- 暂不支持真实自动对焦、虚拟卡写入、原厂照片回放、视频录制或完整原厂图像处理流水线。屏幕上的 NO CARD 属预期现象，画质与曝光结果不用于真机评测。
- 只验证了 ILCE-7RM5 4.00 内核。Hearts-Ace 4.83 指社区应用版本。其他官方内核、不同机型以及改变函数布局的应用未验证。
- 原厂休眠后的唤醒需重新启动同一机身，未确认的菜单操作可能丢失。快速待机保留当前会话，无法替代关机保存。

## 安全声明

**本项目为独立的个人研究与调试项目，与 Sony 无隶属或官方认证关系。** 仅用于本机离线虚拟环境。仓库不提供原厂固件、解密密钥、可刷写升级包或真机刷写支持。

1. 仅使用自己有权使用的固件、资源和兼容构建。不要把实验镜像、启动脚本或修改后的分区写入实体相机、存储卡或物理磁盘。虚拟机通过测试不代表实体设备可用。
2. 把导入的应用和固件视为可执行代码。摘要和结构校验只能确认文件一致性。请在独立、无敏感数据的低权限环境中运行可信输入，保持虚拟网络关闭，避免映射真实设备。QEMU 和 Unicorn 的隔离能力有限。
3. 默认使用动态标板。选择本地图片或视频时，请避免泄露私人内容。摄像头需主动启用，唤醒不会自动重开。分享截图、存档或调试日志前请检查其中的路径、标识和画面。
4. 更换镜像、恢复出厂或重新构建前，关机并备份 `R5_lab/phase4/peer/bodies/`。仅在确认保存成功后退出。不要把个人存档、原始固件或运行日志提交到 Git。
5. 若发现可能影响主机或设备安全的问题，请优先使用仓库可用的私密报告渠道。公开 Issue 请仅附脱敏的复现条件，不要上传密钥、原厂镜像或个人数据。

## 版本与来源

[首次设置与持久化 v0.5](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.5) → [虚拟取景与模型曝光 v0.6](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.6) → [原厂 CP 曝光和控件 v0.7](https://github.com/Ottozry/a7rv-qemu/releases/tag/v0.7)。稳定版本合入 `main`，日常开发使用 `dev`。后续目标见[开发计划](R5_lab/ROADMAP.md)。

项目使用 ChatGPT 辅助开发，供个人测试和调试。虚拟板设计参考 [chocotan 的 α7C II 项目](https://github.com/chocotan/a7c2-qemu/tree/a372e5ad3b6826a33a1bd9604c45b3d173625217/source/cp-boot/platform)。[上游许可记录](R5_lab/phase4/peer/v6/LICENSE-a7c2.txt) · [社区应用兼容性说明](R5_lab/phase4/peer/community/README.md)。
