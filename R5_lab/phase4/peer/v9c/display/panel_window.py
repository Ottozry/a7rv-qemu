"""Inspect the ILCE-7RM5 4.00 RGB888 panel without accessing a guest.

run(bench_folder, process=None) attaches to one isolated live backend.
--replay [archive] browses retained LCD samples without an input endpoint.
--replay [archive] --check verifies raw frame extents without opening Tk.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import stat
import time

V9C = Path(__file__).resolve().parents[1]
DEFAULT_REPLAY = V9C / "runs" / "163-main-adc"
WIDTH, HEIGHT = 1024, 682
FRAME_BYTES = WIDTH * HEIGHT * 3
# pair/cp-pad.inc, manual/fg.inc, tpu.inc. A wheel pulse is just a
# physical input. Its current assignment is determined by the firmware.
KEYS = {
    "e": "确定", "u": "上", "d": "下", "l": "左", "r": "右", "m": "菜单",
    "[": "后左拨轮 −", "]": "后左拨轮 +", "-": "前拨轮 −", "+": "前拨轮 +",
    "<": "控制轮 −", ">": "控制轮 +", "5": "模式 M", "1": "自动模式",
}
SHORTCUTS = {"Up": "u", "Down": "d", "Left": "l", "Right": "r",
             "Return": "e", "KP_Enter": "e", "KP_Add": "+", "KP_Subtract": "-",
             "bracketleft": "[", "bracketright": "]", "less": "<", "greater": ">"}


def _identity(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def read_panel(path: Path, previous=None):
    """Read at most one complete panel. Ignore a concurrent publication."""
    st = path.stat()
    if st.st_size != FRAME_BYTES or not stat.S_ISREG(st.st_mode):
        raise ValueError(f"{path.name} 长度异常（{st.st_size} 字节）")
    key = _identity(st)
    if previous == key:
        return previous, None
    # Desk publishes by atomic rename. A Windows writer can retry on its
    # next poll. Release this handle before decoding or drawing the frame.
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != FRAME_BYTES:
            raise ValueError("面板正在更新")
        data = stream.read(FRAME_BYTES + 1)
    if len(data) != FRAME_BYTES or key != _identity(path.stat()):
        raise ValueError("面板正在更新")
    return key, data


def _tail(path: Path, size=16384):
    """Bound polling cost and discard an unfinished last TSV record."""
    try:
        with path.open("rb") as f:
            header = f.readline(4096).decode("utf-8-sig", "replace").rstrip("\r\n").split("\t")
            pos = f.tell()
            if os.fstat(f.fileno()).st_size > pos + size:
                f.seek(-size, 2)
                f.readline(size)
            raw = f.read(size)
    except OSError:
        return []
    rows = []
    for s in raw.decode("utf-8", "replace").split("\n")[:-1]:
        fields = s.rstrip("\r").split("\t")
        if len(fields) == len(header):
            rows.append(dict(zip(header, fields)))
    return rows


def bench_status(folder: Path):
    health = _tail(folder/"status"/"health.tsv") or _tail(folder/"health.tsv")
    actions = _tail(folder/"actions.tsv")
    event = next((v for v in reversed(actions) if v.get("event") in
                  ("switch", "setup", "test")), {})
    return (health[-1] if health else {}), event


def key_from_event(event):
    # Ignore Ctrl / Alt shortcuts and input method sequences.
    if event.state & (0x4 | 0x8 | 0x20000):
        return None
    char = SHORTCUTS.get(event.keysym, (event.char or "").lower())
    return char if char in KEYS else None


class Live:
    """File endpoints are confined to a single, fresh bench directory."""
    def __init__(self, folder: Path, process=None):
        self.folder = Path(folder).resolve()
        if self.folder.parent != (V9C/"bench").resolve():
            raise ValueError("实时面板只允许连接 v9c/bench 下的单次运行目录")
        self.process = process
        self.stamp = None
        self.closing = False

    def ended(self):
        return self.process is not None and self.process.poll() is not None

    def ready(self):
        key = self.folder/"switch.in"
        return (not self.closing and not self.ended() and key.is_file() and
                not key.is_symlink() and not (self.folder/"stop.in").exists())

    def poll_frame(self):
        self.stamp, rgb = read_panel(self.folder/"panel.rgb", self.stamp)
        return rgb

    def send(self, char: str):
        if char not in KEYS:
            raise ValueError("不支持的触点")
        if not self.ready():
            return False
        # No O_CREAT: a stale folder cannot start a new input endpoint.
        flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0)
        fd = os.open(self.folder/"switch.in", flags)
        try:
            if os.write(fd, char.encode("ascii")) != 1:
                raise OSError("触点写入失败")
        finally:
            os.close(fd)
        return True

    def stop(self):
        if not self.closing and not self.ended():
            try:
                with (self.folder/"stop.in").open("xb") as f:
                    f.write(b"1\n")
            except FileExistsError:
                pass
            except FileNotFoundError:
                # WSL is still preparing the private reset image. The
                # launcher's finally block will stop this exact session.
                if self.process is None:
                    raise
        self.closing = True


def replay_files(folder: Path):
    if not folder.is_dir():
        raise ValueError(f"未找到归档目录 {folder}")
    items = []
    for path in folder.glob("lcd-*.bin"):
        m = re.fullmatch(r"lcd-(\d+)\.bin", path.name)
        if m and path.is_file():
            n = int(m[1])
            # 000000 is a rolling slot, never the first frame.
            items.append((n == 0, n, path))
    if not items:
        raise ValueError("未找到 lcd-*.bin 原始面板帧")
    return [p for _, _, p in sorted(items)]


def check_replay(folder: Path):
    """Reproducible byte stream in display order. No output files."""
    paths = replay_files(folder)
    h = hashlib.sha256()
    for p in paths:
        _, data = read_panel(p)
        h.update(data)
    return len(paths), h.hexdigest()


def fit(width, height):
    factor = min(max(width, 1)/WIDTH, max(height, 1)/HEIGHT)
    return max(1, round(WIDTH*factor)), max(1, round(HEIGHT*factor))


def _image(tk, parent, rgb: bytes, w, h):
    """Single raw RGB plane. All controls and status stay outside it."""
    if len(rgb) != FRAME_BYTES:
        raise ValueError("RGB888 面板不完整")
    try:
        from PIL import Image, ImageTk
    except ImportError:
        ppm = b"P6\n1024 682\n255\n" + rgb
        original = tk.PhotoImage(master=parent, data=ppm, format="PPM")
        shrink = max(1, (WIDTH+w-1)//w, (HEIGHT+h-1)//h)
        return original if shrink == 1 else original.subsample(shrink, shrink)
    image = Image.frombytes("RGB", (WIDTH, HEIGHT), rgb)
    if (w, h) != image.size:
        image = image.resize((w, h), getattr(Image, "Resampling", Image).LANCZOS)
    return ImageTk.PhotoImage(image, master=parent)


BG, DARK, INK, SUB = "#171b20", "#0b0d10", "#eff3f6", "#aeb9c4"
BTN, ACTIVE, ACCENT = "#303a46", "#445362", "#7ddac8"


class Window:
    def __init__(self, tk, root, folder, live=None, files=None):
        self.tk, self.root, self.folder = tk, root, folder
        self.live, self.files = live, files
        self.rgb = self.photo = None
        self.controls = []
        self.index = -1
        self.frames = 0
        self.playing = False
        self.resize_id = self.play_id = None
        self.status_at = 0
        self.held = set()
        self.last_event = None
        root.title("A7R V   ·   v0.9   /   " + ("原厂实时面板" if live else "验收帧浏览") + "   ·   " + folder.name[:18])
        root.configure(bg=BG)
        extra = 242 if live else 28
        w = min(WIDTH+extra, max(720, root.winfo_screenwidth()-64))
        h = min(HEIGHT+144, max(540, root.winfo_screenheight()-106))
        root.geometry(f"{w}x{h}")
        root.minsize(720, 540)
        head = self.bar(root, 14, 10)
        self.label(head, "ILCE-7RM5   /   4.00", 12, INK, True).pack(side="left")
        self.label(head, "双板冷启动" if live else "离线验收帧", 10, ACCENT).pack(side="left", padx=18)
        self.label(head, "1024 × 682   RGB888").pack(side="right")
        foot = self.bar(root, 14, 9, side="bottom")
        self.message = self.label(foot, "正在等待原厂面板…" if live else "")
        self.message.pack(side="left")
        self.note = self.label(foot, "")
        self.note.pack(side="right")
        if live:
            self._keypad()
        else:
            self._transport()
        # A plain label keeps OS text, icons and animations off the RGB plane.
        self.plane = tk.Label(root, bg=DARK, borderwidth=0, highlightthickness=0)
        self.plane.pack(fill="both", expand=True, padx=(14, 0 if live else 14))
        self.plane.bind("<Configure>", self._resize)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyPress>", self._key)
        root.bind("<KeyRelease>", lambda ev: self.held.discard(ev.keycode))
        root.bind("<FocusOut>", lambda ev: self.held.clear())
        if live:
            root.after(1, self.poll)
        else:
            root.after(1, lambda: self.show(0))

    def bar(self, parent, x, y, side="top"):
        row = self.tk.Frame(parent, bg=BG)
        row.pack(side=side, fill="x", padx=x, pady=y)
        return row

    def label(self, parent, text, size=10, color=SUB, bold=False):
        return self.tk.Label(parent, text=text, fg=color, bg=BG, anchor="w",
                             font=("Microsoft YaHei UI", -size-3, "bold" if bold else "normal"))

    def button(self, parent, text, cmd):
        return self.tk.Button(parent, text=text, command=cmd, font=("Microsoft YaHei UI", -14),
                              relief="flat", borderwidth=0, bg=BTN, fg=INK, padx=6, pady=6,
                              activebackground=ACTIVE, activeforeground=INK, disabledforeground="#778493",
                              cursor="hand2", takefocus=True)

    def _keypad(self):
        side = self.tk.Frame(self.root, bg=BG, width=204)
        side.pack(side="right", fill="y", padx=12)
        side.pack_propagate(False)
        self.label(side, "机身按键", 11, INK, True).pack(anchor="w")
        for spec in ((("u", "↑"),), (("l", "←"), ("e", "确定"), ("r", "→")),
                     (("d", "↓"),), (("m", "MENU    ·    M"),)):
            row = self.bar(side, 0, 2)
            for ch, name in spec:
                btn = self.button(row, name, lambda key=ch: self.send(key))
                btn.pack(side="left", expand=True, fill="x", padx=2)
                self.controls.append(btn)
        for title, spec in (
            ("后左拨轮", (("[", "−    ["), ("]", "+    ]"))),
            ("前拨轮", (("-", "−    -"), ("+", "+    +"))),
            ("控制轮", (("<", "−    <"), (">", "+    >"))),
            ("模式盘", (("5", "M    5"), ("1", "自动    1"))),
        ):
            self.label(side, title).pack(anchor="w", pady=(6, 1))
            row = self.bar(side, 0, 0)
            for key, name in spec:
                btn = self.button(row, name, lambda ch=key: self.send(ch))
                btn.pack(side="left", fill="x", expand=True, padx=2)
                self.controls.append(btn)
        hint = self.label(side, "初次设置约需 40 秒。\n手动输入会结束自动引导。\n请等待相机响应后再操作。", 9)
        hint.pack(anchor="w", pady=8)
        for b in self.controls:
            b.configure(state="disabled")
        def compact(event):
            # Preserve all hardware contacts, including M, on small desktops.
            short = event.height < 540
            for b in self.controls:
                b.configure(pady=1 if short else 6)
            hint.configure(text="手动输入会结束自动引导。" if short else
                           "初次设置约需 40 秒。\n手动输入会结束自动引导。\n请等待相机响应后再操作。")
        side.bind("<Configure>", compact)

    def _transport(self):
        row = self.bar(self.root, 14, 6, side="bottom")
        for text, cmd in (("上一帧", lambda:self.step(-1)), ("播放", self.toggle),
                          ("下一帧", lambda:self.step(1))):
            b = self.button(row, text, cmd)
            b.pack(side="left", padx=(0, 5))
            if text == "播放":
                self.play_button = b
        self.slider = self.tk.Scale(row, from_=1, to=len(self.files), resolution=1,
                  showvalue=False, orient="horizontal", bg=BG, fg=INK, troughcolor=DARK,
                  borderwidth=0, highlightthickness=0, activebackground=ACCENT, sliderlength=14,
                  command=self.seek, takefocus=False)
        self.slider.pack(side="right", padx=4, fill="x", expand=True)

    def _resize(self, event):
        if self.resize_id is not None:
            self.root.after_cancel(self.resize_id)
        self.resize_id = self.root.after(70, self.redraw)

    def redraw(self):
        if self.resize_id is not None:
            self.root.after_cancel(self.resize_id)
            self.resize_id = None
        if self.rgb is not None:
            w, h = fit(self.plane.winfo_width(), self.plane.winfo_height())
            self.photo = _image(self.tk, self.root, self.rgb, w, h)
            self.plane.configure(image=self.photo)

    def _key(self, event):
        if self.live:
            ch = key_from_event(event)
            if ch:
                if event.keycode not in self.held:
                    self.held.add(event.keycode)
                    self.send(ch)
                return "break"
        else:
            if event.keysym in ("Left", "Right"):
                self.step(-1 if event.keysym == "Left" else 1)
            elif event.keysym == "space" and event.widget.winfo_class() != "Button":
                self.toggle()
            else:
                return
            return "break"

    def send(self, key):
        try:
            if self.live.send(key):
                self.message.configure(text=f"已排队   {KEYS[key]}   ·   请等待原厂响应")
        except OSError:
            self.message.configure(text="未写入触点，请检查后端状态")

    def poll(self):
        now = time.monotonic()
        try:
            data = self.live.poll_frame()
            if data is not None:
                self.frames += 1
                self.rgb = data
                self.redraw()
                if self.frames == 1:
                    self.message.configure(text="面板已连接   ·   方向键移动，回车确定")
        except FileNotFoundError:
            if self.frames:
                self.message.configure(text="等待面板恢复   ·   保留上一帧")
        except (OSError, ValueError):
            self.message.configure(text="未收到完整面板帧，等待下次刷新")
        ended = self.live.ended()
        if now >= self.status_at or ended:
            self.status_at = now+.6
            enabled = self.live.ready()
            for b in self.controls:
                b.configure(state="normal" if enabled else "disabled")
            health, event = bench_status(self.folder)
            elapsed = health.get("elapsed_s", "")
            stamp = f"宿主 {int(float(elapsed))} 秒   ·   " if re.fullmatch(r"\d{1,9}(?:\.\d+)?", elapsed) else ""
            self.note.configure(text=stamp+f"已读 {self.frames} 帧")
            if event and event != self.last_event:
                self.last_event = event
                kind = {"switch":"手动输入", "setup":"初始化引导", "test":"测试输入"}[event["event"]]
                self.message.configure(text=f"{kind}   ·   {KEYS.get(event.get('data'), '机身触点')} 已送至硬件接口")
        if ended:
            self.message.configure(text=f"后端已退出   ·   退出码 {self.live.process.poll()}")
        else:
            self.root.after(120, self.poll)

    def close(self):
        if self.live:
            try:
                self.live.stop()
            except OSError:
                self.message.configure(text="停止请求未送达，请确认运行目录可用后重试")
                return
        self.root.destroy()

    def show(self, i):
        if not 0 <= i < len(self.files):
            return
        self.index = i
        path = self.files[i]
        self.slider.set(i+1)
        self.note.configure(text=f"{i+1} / {len(self.files)}   ·   每帧停留 0.8 秒")
        try:
            _, self.rgb = read_panel(path)
        except (OSError, ValueError):
            self.pause()
            self.rgb = self.photo = None
            self.plane.configure(image="")
            self.message.configure(text=f"无法读取完整帧   ·   {path.name}")
            return
        self.redraw()
        suffix = "   ·   末次滚动缓冲" if int(path.stem[4:]) == 0 else ""
        self.message.configure(text=f"{path.name}{suffix}")

    def seek(self, value):
        i = int(float(value))-1
        if self.index != i:
            self.pause()
            self.show(i)

    def step(self, delta):
        self.pause()
        self.show(self.index+delta)

    def pause(self):
        self.playing = False
        if self.play_id is not None:
            self.root.after_cancel(self.play_id)
            self.play_id = None
        self.play_button.configure(text="播放")

    def advance(self):
        self.play_id = None
        self.show(self.index+1)
        if self.playing and self.index < len(self.files)-1:
            self.play_id = self.root.after(800, self.advance)
        else:
            self.pause()

    def toggle(self):
        if self.playing:
            self.pause()
        else:
            if self.index >= len(self.files)-1:
                self.show(0)
            self.playing = True
            self.play_button.configure(text="暂停")
            self.play_id = self.root.after(800, self.advance)


def _window(folder, live=None, files=None):
    import tkinter as tk
    root = tk.Tk()
    Window(tk, root, folder, live=live, files=files)
    root.mainloop()


def run(folder: Path, process=None):
    """Connect to an isolated bench. A close only requests normal shutdown."""
    live = Live(folder, process)
    _window(live.folder, live=live)


def replay(folder: Path = DEFAULT_REPLAY):
    """Display archived RGB samples without constructing live interfaces."""
    folder = Path(folder).resolve()
    _window(folder, files=replay_files(folder))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", type=Path, metavar="BENCH", help="连接正在运行的隔离实例")
    mode.add_argument("--replay", type=Path, nargs="?", const=DEFAULT_REPLAY, metavar="ARCHIVE",
                      help="只读浏览归档帧，默认 163-main-adc")
    cli.add_argument("--check", action="store_true", help="校验回放文件，不打开窗口")
    args = cli.parse_args()
    if args.check and not args.replay:
        cli.error("--check 仅用于 --replay")
    try:
        if args.check:
            n, digest = check_replay(args.replay)
            print(f"{args.replay.name}: {n} RGB888 1024x682, {FRAME_BYTES} bytes each, SHA256 {digest}")
        elif args.replay:
            replay(args.replay)
        else:
            run(args.live)
    except (ValueError, OSError, ImportError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()

