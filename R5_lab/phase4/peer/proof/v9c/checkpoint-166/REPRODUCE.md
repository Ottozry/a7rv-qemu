# v0.9 的三种复核方式

[返回首页](../../../../../../README.md) · [原厂画面](https://ottozry.github.io/a7rv-qemu/v0.9/index.html) · [11 项判定](acceptance.json) · [构建输入](build-inputs.json)

## A　任何读者都能查看的资料

在线打开[交互曲线](https://ottozry.github.io/a7rv-qemu/v0.9/trace.html)中查看 751 次扫描的设备信息，或打开上方的「原厂画面」，用左右方向键切换 20 个实测 LCD 样本。表中的时间是相对于运行开始的宿主时间。样本经过挑选，编号有间隔。原始记录共留存 219 个面板样本，公开版精选其中 20 个。如需离线浏览，可在解压后的源码中打开 `docs/v0.9/trace.html` 或本目录的 `index.html`。

仓库根目录运行以下命令。Python 3.10+ 标准库即可，无需固件、外部联网、管理员权限或 QEMU。

```powershell
python -I -B docs/v0.9/verify_public.py
```

[公开复核程序](../../../../../../docs/v0.9/verify_public.py)核对 11 项联合判定标识、9 份报告及 226 项源码摘要。从窗口、任务、RPC、传感器、逐扫描与测光表重新统计连续时间、任务数、5 个等待队列往返、最近完成的同槽写入、测光新旧样本与积分行。可在脚本中看到逐项依据。摘要用于核对内容一致性，无法单独证明数据来源。

## B　完整实验机才具备的原始证据

封存验证曾读取 305 份原始追踪成员和 290 份源文件清单，并核对本机 609 项文件及 4 个二进制。原始包含运行目录、内存与通信缓冲、原始屏幕采样、工作站配置和依赖快照。它与公开资料分开保存。公开检查从导出的观测表开始，不会从原始指令流复算整个结果。

- [单次构建清单](build-inputs.json)列出 14 项外部输入，以及实验时源码、交付源码和四个已观测二进制的散列。它是本机清单，不表示列出的每项都随仓库分发。
- [交付配置](../../../v9c/release.json)与[运行计划](records/166.plan.json)分别记录实际启动依赖和本次假设。检查顺序为 [系统](../../../v9c/system_check.py)、[光场与 DMA](../../../v9c/sensor_check.py)、[显示](../../../v9c/display/receipts.py)、[测光](../../../v9c/irq/tour_trace.py)、[快门](../../../v9c/manual/idt_exposure.py)及[联合验收](../../../v9c/release_tools/accept.py)。
- 启动时的内部采样快照与最终交付有差异，具体见 `changed_inspection_files`。针对面板窗口和复核工具的改动单独记账。旧分析器中的 `unverified` 是其自身的观察边界。完整复核使用同一运行的多个专题交叉判断。

## C　在已具备依赖的实验机启动

本仓库提供设备模型、启动和分析代码。未验证从空白系统独立重建。实际启动依赖 Windows Python 与 Tk、WSL 发行版 `A7RV-Research`、普通用户 `ubuntu`、QEMU 11.1.2 构建树、Ninja 编译数据库、C 编译器、GLib 及既有的双板构建。临时目录至少留 32 GiB。AP、CP 分别使用 24 GiB、2 GiB 私有稀疏文件。

还需自行准备合法取得的 ILCE-7RM5 4.00 原厂输入、工厂配置、设备树、启动模板及参考依赖。工作站中的 `build/dualboard.board`、`runs/joined`、`out` 和 `reference` 内容不在公开包内。新编译的摘要可能随工具链和目录改变，应独立重新验收。不要改写验收摘要来冒充同一次构建。

在包含 `R5_lab` 的工程根目录执行。第一条检查本机文件和 WSL 依赖，第二条才启动新实例。

```powershell
& '.\R5_lab\启动 A7R V v0.9.cmd' --check
& '.\R5_lab\启动 A7R V v0.9.cmd'
```

每次使用新的临时机身，窗口读取 DSI 输出，触点写入本次实例。默认宿主上限 1,800 秒，`--seconds` 接受 60 至 3,600 秒。该上限与菜单的节电计时独立。按键会取消自动首设，交互版不会自行改变曝光、模式或节电设置。关闭窗口仅请求停止本实例。

### 更换光场

默认素材为 [v0.8 模拟样片包](https://github.com/Ottozry/a7rv-qemu/releases/download/v0.8/a7rv-v0.8-ARW.zip) 中的 `samples/ARW/DSC00001.ARW`。原厂 ARW 格式很多，工具只接受本实验限定的小端单条带未压缩 RGGB。选用其他已获授权的兼容输入时，在已有依赖的实验机使用如下命令。

```powershell
$Target = python -B -X utf8 R5_lab/phase4/peer/v9c/target.py 'D:\Photos\example.ARW'
if ($LASTEXITCODE -eq 0) { & '.\R5_lab\启动 A7R V v0.9.cmd' --target $Target }
```

交互入口持续平移场景。第 166 组使用独立验收输入，先在固定视角按 VD 偏移 0、16、32 给出 Q12 照度 4096、12288、4096，第 45 个间隔后再平移。日常操作不自动重现这些实验步骤。
