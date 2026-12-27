"""Build the public demos with python docs/build_pages.py <empty gh-pages worktree>."""
import argparse
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PEER = Path("R5_lab/phase4/peer")
CHECKPOINT = PEER / "proof/v9c/checkpoint-166"
REPO = "https://github.com/Ottozry/a7rv-qemu"
LINK = re.compile(r'\b(?:href|src|poster|data-picture)="([^"]+)"')


def build(out):
    if out.exists() and any(p.name != ".git" for p in out.iterdir()):
        raise SystemExit("Use an empty directory or a new gh-pages worktree.")
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    files = {Path(s) for s in tracked.decode().split("\0") if s}
    out.mkdir(parents=True, exist_ok=True)
    (out / ".nojekyll").touch()

    def copy(src, dest, substitutions=()):
        if src not in files:
            raise ValueError(f"Missing tracked resource: {src}")
        data = (ROOT / src).read_bytes()
        for old, new in substitutions:
            if old.encode() not in data:
                raise ValueError(f"{src}: missing {old}")
            data = data.replace(old.encode(), new.encode())
        path = out / dest
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    # Use short, stable URLs while keeping the offline bundle self-contained.
    v9 = Path("v0.9")
    copy(Path("docs/v0.9/trace.html"), v9 / "trace.html",
         [("../../" + CHECKPOINT.as_posix() + "/", "./")])
    copy(CHECKPOINT / "index.html", v9 / "index.html", [
        ('href="README.md"', f'href="{REPO}/blob/main/{CHECKPOINT.as_posix()}/README.md"'),
        ('href="REPRODUCE.md"', f'href="{REPO}/blob/main/{CHECKPOINT.as_posix()}/REPRODUCE.md"'),
        ('</span><a href=', '</span><a href="trace.html">751 次扫描交互图</a><a href='),
    ])
    for item in ["proof/irq/scan-166.json", "proof/sensor.json", "proof/exposure.json",
                 "proof/display.json", "samples.json", "system/tasks.tsv"]:
        copy(CHECKPOINT / item, v9 / item)
    for f in files:
        if f.parent == CHECKPOINT / "frames" and re.fullmatch(r"\d+\.png", f.name):
            copy(f, v9 / "frames" / f.name)
    for version in range(5, 9):
        src, dest = PEER / f"proof/v{version}", Path(f"v0.{version}")
        replacements = [(f"../../{dest}.md", f"{REPO}/blob/main/{PEER.as_posix()}/{dest}.md")]
        if version == 8:
            copy(PEER / "v8/version.json", dest / "version.json")
            replacements.append(("../../v8/version.json", "version.json"))
        copy(src / "index.html", dest / "index.html", replacements)
        for f in files:
            if src in f.parents and f.suffix.lower() in {
                ".png", ".jpg", ".webm", ".json", ".jsonl", ".tsv", ".txt"
            }:
                copy(f, dest / f.relative_to(src))

    (out / "index.html").write_text(HOME, encoding="utf-8", newline="\n")
    for page in out.rglob("*.html"):
        for link in LINK.findall(page.read_text("utf-8")):
            url = urlsplit(link)
            if url.scheme or not url.path:
                continue
            target = (page.parent / url.path).resolve()
            if not target.is_relative_to(out.resolve()) or not target.is_file():
                raise ValueError(f"{page}: broken link {link}")


HOME = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>α7R V 虚拟相机 · 在线实录</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#101c28;color:#edf5fb;font:17px/1.7 system-ui,sans-serif}
main{max-width:1024px;margin:auto;padding:clamp(20px,5vw,56px)}a{color:#91d4ff;text-underline-offset:5px}
h1{font-size:clamp(28px,5vw,44px);margin:.25em 0}p{color:#bfd0dc}nav{display:flex;flex-wrap:wrap;gap:12px 24px}
nav a{display:block}header{display:flex;justify-content:space-between;color:#ffc779}img{display:block;width:100%;margin-top:28px}
strong a{background:#ffbe69;color:#101c28;display:inline-block;text-decoration:none;padding:10px 18px;border-radius:5px}
strong{display:flex;gap:12px;flex-wrap:wrap}strong a+a{background:#c8e6f9}a:hover{text-decoration:underline}
</style>
<main><header>ILCE-7RM5　/　v0.9<a href="https://github.com/Ottozry/a7rv-qemu">GitHub 仓库 ↗</a></header>
<h1>α7R V 虚拟相机 · 在线实录</h1>
<p>光照变强后，快门读数和取景画面会同时更新吗？拖动时间轴，从 LCD 94 往后看三次扫描，对照原厂 4.00 的曝光设置和面板输出。</p>
<strong><a href="v0.9/trace.html">查看 751 次扫描交互图 →</a><a href="v0.9/index.html">浏览 20 张关键画面 →</a></strong>
<a href="v0.9/index.html#94"><img src="v0.9/frames/94.png" alt="LCD 94，快门读数已更新，画面仍来自上一次曝光" width="1024" height="682" style="height:auto"></a>
<p>第 166 组实验 · LCD 94　点击画面可进入图册，用方向键逐张比较。</p>
<h2>历版实录</h2><nav><a href="v0.8/index.html">v0.8 拍摄与回放</a><a href="v0.7/index.html">v0.7 曝光与唤醒</a>
<a href="v0.6/index.html">v0.6 取景实录</a><a href="v0.5/index.html">v0.5 开关机与设置</a></nav>
</main></html>
"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
