"""Widgets Wisp opens when showing beats telling: charts, pictures and interactive explainers.

Claude asks for one by putting a small block in the written part of its reply:

    ```show-chart
    {"type": "line", "title": "Sydney this week", "x": ["Mon", "Tue"], "series": [{"name": "°C", "values": [24, 27]}]}
    ```
    ```show-image
    https://example.com/photo.jpg
    Caption (optional)
    ```
    ```show-interactive
    <h1>…</h1> … any HTML, CSS and JavaScript …
    ```
    ```show-chat
    ```                       (open the Chat widget, for text worth reading or copying)

Wisp takes the blocks out of the reply, opens the widgets, and the Chat widget keeps links that reopen them.
"""
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

import holo
import i18n
from panels import Panel

L = lambda en, zh: zh if i18n.is_zh() else en
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "workspace" / "output" / "interactives"


from show_blocks import extract, wants_chat  # noqa: E402,F401  (kept here for older imports)


# ====================================================================== chart
PALETTE = None


def palette(accent):
    return [accent, holo.AMBER, holo.GREEN, "#b48cff", "#ff7aa8", "#7fe7ff", "#ffd86b", "#8aa1ff"]


def through(pts, steps=8):
    """A smooth curve that passes exactly through every point (Catmull-Rom), without overshooting much."""
    out = []
    p = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(1, len(p) - 2):
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p[i - 1], p[i], p[i + 1], p[i + 2]
        for k in range(steps):
            t = k / steps
            t2, t3 = t * t, t * t * t
            out.append((0.5 * (2 * x1 + (-x0 + x2) * t + (2 * x0 - 5 * x1 + 4 * x2 - x3) * t2 + (-x0 + 3 * x1 - 3 * x2 + x3) * t3),
                        0.5 * (2 * y1 + (-y0 + y2) * t + (2 * y0 - 5 * y1 + 4 * y2 - y3) * t2 + (-y0 + 3 * y1 - 3 * y2 + y3) * t3)))
    out.append(pts[-1])
    return out


def nice_ticks(lo, hi, n=5):
    if hi == lo:
        hi = lo + (abs(lo) or 1)
    span = hi - lo
    step = 10 ** math.floor(math.log10(span / n))
    for m in (1, 2, 2.5, 5, 10):
        if span / (step * m) <= n:
            step *= m
            break
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + step * 0.5:
        ticks.append(round(v, 10))
        v += step
    return ticks


def fmt(v, unit=""):
    if v is None:
        return "–"
    a = abs(v)
    if a >= 1e9:
        s = f"{v / 1e9:.1f}B"
    elif a >= 1e6:
        s = f"{v / 1e6:.1f}M"
    elif a >= 1e4:
        s = f"{v / 1e3:.1f}k"
    elif a >= 100 or float(v).is_integer():
        s = f"{v:,.0f}"
    else:
        s = f"{v:.2f}".rstrip("0").rstrip(".")
    s = s.replace(".0B", "B").replace(".0M", "M").replace(".0k", "k")
    if unit in ("$", "£", "€", "¥", "A$"):
        return unit + s
    return s + (unit if unit in ("%", "°", "°C", "°F") else (" " + unit if unit else ""))


class ChartPanel(Panel):
    kind = "chart"
    persist_open = False      # only opens when Wisp shows something
    title = ("CHART", "图表")
    size = (520, 360)
    min_size = (320, 220)

    def build(self):
        self.spec = self.data.get("spec", {})
        self.cv = tk.Canvas(self.body, bg=holo.PANEL, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Motion>", self._hover)
        self.cv.bind("<Leave>", lambda e: self.cv.delete("tip"))
        self._hits = []

    def header_text(self):
        return (self.data.get("title") or L("Chart", "图表"))[:48]

    def update(self, **data):
        self.data.update(data)
        self.spec = self.data.get("spec", {})
        self.set_title()
        self.draw()

    def resized(self, w, h):
        self.W, self.H = w, h
        self.draw()

    # ----- drawing -----
    def draw(self):
        c, s, f = self.cv, self.s, self.f
        c.delete("all")
        self._hits = []
        sp = self.spec
        kind = str(sp.get("type", "bar")).lower()
        W, H = getattr(self, "W", 500), getattr(self, "H", 300)
        series = self._series()
        cols = palette(self.accent)
        top = 6 * s
        # legend
        names = [x["name"] for x in series if x.get("name")]
        if kind not in ("pie", "donut") and len(names) > 1:
            x = 4 * s
            for i, name in enumerate(names):
                c.create_rectangle(x, top + 4 * s, x + 8 * s, top + 12 * s, fill=cols[i % len(cols)], outline="")
                tid = c.create_text(x + 13 * s, top + 8 * s, text=name, anchor="w", font=f["small"], fill=holo.DIM)
                x = (c.bbox(tid) or (0, 0, x + 60 * s, 0))[2] + 14 * s
            top += 22 * s
        note = sp.get("note") or sp.get("source")
        bottom = H - (18 * s if note else 2 * s)
        if note:
            c.create_text(4 * s, H - 4 * s, text=str(note)[:120], anchor="sw", font=f["small"], fill=holo.MUTED)
        if not series:
            c.create_text(W / 2, H / 2, text=L("No data to show", "没有可显示的数据"), font=f["body"], fill=holo.DIM)
            return
        if kind in ("pie", "donut"):
            self._pie(series[0], top, bottom, W, cols, donut=kind == "donut")
        elif kind == "scatter":
            self._xy(series, top, bottom, W, cols, scatter=True)
        else:
            self._xy(series, top, bottom, W, cols, kind=kind)

    def _series(self):
        sp = self.spec
        out = []
        raw = sp.get("series")
        if raw is None and "values" in sp:
            raw = [{"name": sp.get("y_label", ""), "values": sp["values"]}]
        if raw is None and "points" in sp:
            raw = [{"name": "", "points": sp["points"]}]
        for item in raw or []:
            if isinstance(item, dict):
                vals = item.get("values")
                pts = item.get("points")
                clean = lambda v: float(v) if isinstance(v, (int, float)) else None
                out.append({"name": str(item.get("name", "")),
                            "values": [clean(v) for v in vals] if vals is not None else None,
                            "points": [(float(p[0]), float(p[1])) for p in pts if len(p) >= 2] if pts else None})
        return out

    def _xy(self, series, top, bottom, W, cols, kind="bar", scatter=False):
        c, s, f = self.cv, self.s, self.f
        sp = self.spec
        unit = str(sp.get("unit", ""))
        labels = [str(x) for x in sp.get("x", [])]
        if scatter:
            pts = [p for x in series for p in (x["points"] or [])]
            if not pts:
                return
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            xt = nice_ticks(min(xs), max(xs))
        else:
            n = max(len(labels), max(len(x["values"] or []) for x in series))
            labels += [""] * (n - len(labels))
            ys = [v for x in series for v in (x["values"] or []) if v is not None]
            if not ys:
                return
        lo, hi = min(ys), max(ys)
        if kind == "bar" or kind == "area":
            lo = min(0, lo)
            hi = max(0, hi)
        yt = nice_ticks(lo, hi)
        ylo, yhi = yt[0], yt[-1]
        label_w = max(f["small"].measure(fmt(v, unit)) for v in yt) + 10 * s
        x0, x1 = label_w + 4 * s, W - 8 * s
        ylab = sp.get("y_label")
        if ylab:
            c.create_text(4 * s, top, text=str(ylab), anchor="nw", font=f["small"], fill=holo.MUTED)
            top += 16 * s
        y0, y1 = top + 6 * s, bottom - (34 * s if sp.get("x_label") else 22 * s)
        Y = lambda v: y1 - (v - ylo) / ((yhi - ylo) or 1) * (y1 - y0)
        grid = holo.mix(holo.PANEL, self.accent, 0.12)
        for v in yt:
            c.create_line(x0, Y(v), x1, Y(v), fill=grid, dash=(2, 4) if v else ())
            c.create_text(x0 - 6 * s, Y(v), text=fmt(v, unit), anchor="e", font=f["small"], fill=holo.DIM)
        if sp.get("x_label"):
            c.create_text((x0 + x1) / 2, bottom - 2 * s, text=str(sp["x_label"]), anchor="s", font=f["small"],
                          fill=holo.MUTED)
        if scatter:
            X = lambda v: x0 + (v - xt[0]) / ((xt[-1] - xt[0]) or 1) * (x1 - x0)
            for v in xt:
                c.create_text(X(v), y1 + 6 * s, text=fmt(v), anchor="n", font=f["small"], fill=holo.DIM)
            for i, ser in enumerate(series):
                col = cols[i % len(cols)]
                for px, py in ser["points"] or []:
                    cx, cy = X(px), Y(py)
                    c.create_oval(cx - 4 * s, cy - 4 * s, cx + 4 * s, cy + 4 * s, fill=col, outline=holo.PANEL)
                    self._hits.append(((cx - 7 * s, cy - 7 * s, cx + 7 * s, cy + 7 * s),
                                       f"{ser['name'] + ': ' if ser['name'] else ''}{fmt(px)}, {fmt(py, unit)}", cx, cy))
            return
        n = len(labels)
        band = (x1 - x0) / max(1, n)
        every = max(1, math.ceil(max(f["small"].measure(x) for x in labels + [""]) / max(1, band - 6 * s)))
        for j, lab in enumerate(labels):
            if j % every == 0:
                c.create_text(x0 + band * (j + 0.5), y1 + 6 * s, text=lab, anchor="n", font=f["small"], fill=holo.DIM)
        zero = Y(max(ylo, min(0, yhi)))
        if kind == "bar":
            k = len(series)
            gap = band * 0.22
            bw = (band - gap) / k
            for i, ser in enumerate(series):
                col = cols[i % len(cols)]
                for j, v in enumerate(ser["values"] or []):
                    if v is None:
                        continue
                    bx = x0 + band * j + gap / 2 + bw * i
                    top_y = Y(v)
                    c.create_rectangle(bx + 1, min(top_y, zero), bx + bw - 1, max(top_y, zero),
                                       fill=holo.mix(holo.PANEL, col, 0.75), outline=col)
                    c.create_line(bx + 1, top_y, bx + bw - 1, top_y, fill=holo.mix(col, "#ffffff", 0.4), width=2)
                    tip = f"{labels[j]}  ·  {ser['name'] + ' ' if ser['name'] else ''}{fmt(v, unit)}"
                    self._hits.append(((bx, min(top_y, zero) - 4 * s, bx + bw, max(top_y, zero) + 4 * s), tip,
                                       bx + bw / 2, top_y))
        else:
            for i, ser in enumerate(series):
                col = cols[i % len(cols)]
                pts = [(x0 + band * (j + 0.5), Y(v)) for j, v in enumerate(ser["values"] or []) if v is not None]
                if len(pts) >= 2:
                    if kind == "area":
                        curve = through(pts) if len(pts) > 2 and sp.get("smooth", True) else pts
                        poly = [(pts[0][0], zero)] + curve + [(pts[-1][0], zero)]
                        c.create_polygon(*[q for p in poly for q in p], fill=holo.mix(holo.PANEL, col, 0.22),
                                         outline="")
                    line = through(pts) if len(pts) > 2 and sp.get("smooth", True) else pts
                    c.create_line(*[q for p in line for q in p], fill=col, width=max(2, int(2 * s)))
                for (px, py), j in zip(pts, [j for j, v in enumerate(ser["values"] or []) if v is not None]):
                    if len(pts) <= 40:
                        c.create_oval(px - 3 * s, py - 3 * s, px + 3 * s, py + 3 * s, fill=holo.PANEL, outline=col,
                                      width=2)
                    v = ser["values"][j]
                    tip = f"{labels[j]}  ·  {ser['name'] + ' ' if ser['name'] else ''}{fmt(v, unit)}"
                    self._hits.append(((px - band / 2, y0, px + band / 2, y1), tip, px, py))

    def _pie(self, ser, top, bottom, W, cols, donut=True):
        c, s, f = self.cv, self.s, self.f
        unit = str(self.spec.get("unit", ""))
        labels = [str(x) for x in self.spec.get("x", [])]
        vals = [max(0.0, v or 0.0) for v in ser["values"] or []]
        total = sum(vals) or 1
        size = min(bottom - top - 8 * s, W * 0.55)
        cx, cy, r = 8 * s + size / 2, (top + bottom) / 2, size / 2
        start = 90.0
        lx = cx + r + 22 * s
        ly = cy - len(vals) * 11 * s
        for i, v in enumerate(vals):
            col = cols[i % len(cols)]
            extent = -v / total * 360
            if abs(extent) >= 359.9:
                c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=holo.mix(holo.PANEL, col, 0.8), outline=holo.PANEL, width=2)
            elif v:
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=extent,
                             fill=holo.mix(holo.PANEL, col, 0.8), outline=holo.PANEL, width=2)
            mid = math.radians(start + extent / 2)
            name = labels[i] if i < len(labels) else f"#{i + 1}"
            pct = v / total * 100
            self._hits.append(((cx + math.cos(mid) * r * 0.6 - 16 * s, cy - math.sin(mid) * r * 0.6 - 16 * s,
                                cx + math.cos(mid) * r * 0.6 + 16 * s, cy - math.sin(mid) * r * 0.6 + 16 * s),
                               f"{name}  ·  {fmt(v, unit)}  ({pct:.0f}%)", cx + math.cos(mid) * r * 0.6,
                               cy - math.sin(mid) * r * 0.6))
            start += extent
            c.create_rectangle(lx, ly - 4 * s, lx + 8 * s, ly + 4 * s, fill=col, outline="")
            c.create_text(lx + 14 * s, ly, text=f"{name}", anchor="w", font=f["small"], fill=holo.TEXT)
            c.create_text(W - 6 * s, ly, text=f"{pct:.0f}%", anchor="e", font=f["mono"], fill=holo.DIM)
            ly += 22 * s
        if donut:
            ir = r * 0.58
            c.create_oval(cx - ir, cy - ir, cx + ir, cy + ir, fill=holo.PANEL, outline=holo.mix(holo.PANEL, self.accent, 0.3))
            c.create_text(cx, cy - 6 * s, text=fmt(sum(vals), unit), font=f["head"], fill=holo.TEXT)
            c.create_text(cx, cy + 12 * s, text=L("TOTAL", "总计"), font=f["label"], fill=holo.DIM)

    def _hover(self, e):
        c, s, f = self.cv, self.s, self.f
        c.delete("tip")
        for (x1, y1, x2, y2), text, px, py in self._hits:
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                c.create_oval(px - 5 * s, py - 5 * s, px + 5 * s, py + 5 * s, outline=holo.TEXT, width=2, tags="tip")
                tid = c.create_text(0, 0, text=text, anchor="nw", font=f["small"], fill=holo.TEXT, tags="tip")
                bx1, by1, bx2, by2 = c.bbox(tid)
                w, h = bx2 - bx1 + 14 * s, by2 - by1 + 8 * s
                tx = min(max(4, px - w / 2), getattr(self, "W", 500) - w - 4)
                ty = py - h - 12 * s if py - h - 12 * s > 0 else py + 12 * s
                c.coords(tid, tx + 7 * s, ty + 4 * s)
                rect = c.create_rectangle(tx, ty, tx + w, ty + h, fill=holo.PANEL_HI,
                                          outline=holo.mix(holo.PANEL, self.accent, 0.6), tags="tip")
                c.tag_raise(tid, rect)
                return


# ====================================================================== image
def _fetch(src):
    """Bytes of an image from a link or a file on this computer."""
    if re.match(r"^https?://", src):
        import ssl
        import urllib.request
        ctx = None
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0 (Wisp assistant)"})
        with urllib.request.urlopen(req, timeout=15, context=ctx) as res:
            return res.read(25_000_000)
    path = Path(os.path.expanduser(src.replace("file://", "")))
    if not path.is_absolute():
        path = ROOT / "workspace" / path
    return path.read_bytes()


class ImagePanel(Panel):
    kind = "image"
    persist_open = False
    title = ("PICTURE", "图片")
    size = (480, 400)
    min_size = (220, 180)

    def build(self):
        f, A = self.f, self.accent
        bar = tk.Frame(self.body, bg=holo.PANEL)
        bar.pack(side="bottom", fill="x", pady=(6, 0))
        self.caption = tk.Label(bar, text="", bg=holo.PANEL, fg=holo.DIM, font=f["small"], anchor="w")
        self.caption.pack(side="left", fill="x", expand=True)
        for label, fn in ((L("SAVE", "保存"), self.save), (L("COPY LINK", "复制链接"), self.copy_link),
                          (L("OPEN", "打开"), self.open_full)):
            b = tk.Label(bar, text=label, bg=holo.PANEL, fg=holo.mix(holo.PANEL, A, 0.8), font=f["label"],
                         cursor="hand2", padx=6)
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, fn=fn: fn())
        self.cv = tk.Canvas(self.body, bg=holo.PANEL, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.img = None
        self._photo = None
        self._load()

    def header_text(self):
        return (self.data.get("title") or L("Picture", "图片"))[:48]

    def update(self, **data):
        self.data.update(data)
        self.set_title()
        self._load()

    def _load(self):
        src = self.data.get("src", "")
        self.caption.config(text=L("Loading…", "加载中…"))

        def work():
            try:
                from io import BytesIO

                from PIL import Image
                raw = _fetch(src)
                img = Image.open(BytesIO(raw))
                img.load()
                self._raw = raw
                self.win.after(0, lambda: self._loaded(img))
            except Exception as exc:
                msg = L(f"Couldn't load the picture ({exc})", f"无法加载图片（{exc}）")
                self.win.after(0, lambda: self.caption.config(text=msg, fg=holo.RED))
        threading.Thread(target=work, daemon=True).start()

    def _loaded(self, img):
        if self.closed:
            return
        self.img = img.convert("RGBA") if img.mode not in ("RGB", "RGBA") else img
        self.caption.config(text=self.data.get("title", ""), fg=holo.DIM)
        # fit the window to the picture's shape the first time
        if not getattr(self, "_fitted", False):
            self._fitted = True
            s = self.s
            iw, ih = self.img.size
            max_w, max_h = int(620 * s), int(520 * s)
            k = min(1.0, max_w / iw, max_h / ih)
            w, h = max(int(260 * s), int(iw * k) + int(2 * INSET * s)), max(int(200 * s), int(ih * k) + int(90 * s))
            self.win.geometry(f"{w}x{h}")
        self._draw()

    def resized(self, w, h):
        self._draw()

    def _draw(self):
        if self.img is None:
            return
        from PIL import ImageTk
        c = self.cv
        c.update_idletasks()
        W, H = max(20, c.winfo_width()), max(20, c.winfo_height())
        iw, ih = self.img.size
        k = min(W / iw, H / ih)
        im = self.img.resize((max(1, int(iw * k)), max(1, int(ih * k))))
        self._photo = ImageTk.PhotoImage(im)
        c.delete("all")
        c.create_image(W / 2, H / 2, image=self._photo)

    def open_full(self):
        src = self.data.get("src", "")
        if re.match(r"^https?://", src):
            import webbrowser
            webbrowser.open(src)
        else:
            import ui_kit
            ui_kit.open_file(src)

    def copy_link(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(self.data.get("src", ""))
        self.caption.config(text="✓ " + L("Copied", "已复制"), fg=holo.GREEN)

    def save(self):
        if not getattr(self, "_raw", None):
            return
        folder = Path.home() / "Downloads"
        folder.mkdir(exist_ok=True)
        name = re.sub(r"[^\w\- ]+", "", self.data.get("title") or "picture")[:40].strip() or "picture"
        ext = (self.img.format or "png").lower() if self.img is not None and self.img.format else "png"
        path = folder / f"{name}.{ext.replace('jpeg', 'jpg')}"
        i = 2
        while path.exists():
            path = folder / f"{name} ({i}).{ext}"
            i += 1
        path.write_bytes(self._raw)
        self.caption.config(text="✓ " + L(f"Saved to Downloads as {path.name}", f"已保存到“下载”：{path.name}"),
                            fg=holo.GREEN)


INSET = 10

# ====================================================================== interactive (HTML)
THEME = """<style id="wisp-theme">
:root{--bg:#04080c;--panel:#08121a;--panel-hi:#0c1b26;--line:#16323f;--text:#dff6ff;--dim:#7293a3;
--accent:ACCENT_COLOUR;--amber:#ffb547;--green:#45e3a0;--red:#ff5468;color-scheme:dark}
html,body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 "Segoe UI",-apple-system,system-ui,sans-serif}
body{padding:24px 28px}
h1,h2,h3{font-family:Bahnschrift,"DIN Alternate","Segoe UI",sans-serif;letter-spacing:.04em;font-weight:600}
h1{font-size:22px;color:var(--accent);text-transform:uppercase;letter-spacing:.12em;margin:0 0 14px}
a{color:var(--accent)}
button{background:var(--panel-hi);color:var(--text);border:1px solid var(--line);padding:7px 14px;font:inherit;
cursor:pointer;clip-path:polygon(8px 0,100% 0,100% calc(100% - 8px),calc(100% - 8px) 100%,0 100%,0 8px)}
button:hover{border-color:var(--accent);color:var(--accent)}
input,select,textarea{background:var(--panel-hi);color:var(--text);border:1px solid var(--line);padding:6px 8px;font:inherit}
input[type=range]{accent-color:var(--accent);padding:0;border:0;background:none}
.card,.panel{background:var(--panel);border:1px solid var(--line);padding:14px 16px;margin:10px 0}
canvas,svg{max-width:100%}
</style>"""


def _browser_for_app_window():
    """A Chromium browser that can open a page as its own app window (no tabs or address bar)."""
    if sys.platform == "win32":
        import shutil
        for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
                  os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe")):
            if os.path.exists(p):
                return p
        return shutil.which("msedge") or shutil.which("chrome")
    if sys.platform == "darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                  "/Applications/Arc.app/Contents/MacOS/Arc"):
            if os.path.exists(p):
                return p
    return None


def save_interactive(html, title, accent=holo.ACCENT):
    OUT.mkdir(parents=True, exist_ok=True)
    theme = THEME.replace("ACCENT_COLOUR", accent)
    if not re.search(r"<html|<body|<!doctype", html, re.I):
        html = (f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
                f"<meta name='viewport' content='width=device-width,initial-scale=1'>{theme}</head>"
                f"<body>{html}</body></html>")
    elif re.search(r"<head[^>]*>", html, re.I):
        html = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + theme, html, count=1, flags=re.I)
    else:
        html = theme + html
    slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")[:40] or "interactive"
    path = OUT / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}.html"
    path.write_text(html, encoding="utf-8")
    return path


def open_interactive(path, app=None):
    """Open the page in its own window, sized like a widget (falls back to the default browser)."""
    uri = Path(path).resolve().as_uri()
    browser = _browser_for_app_window()
    if browser:
        s = getattr(app, "s", 1.0) if app else 1.0
        w, h = int(760 * s), int(620 * s)
        try:
            sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        except Exception:
            sw, sh = 1920, 1080
        x, y = max(0, sw - w - int(320 * s)), max(0, (sh - h) // 2 - int(40 * s))
        profile = ROOT / "bin" / "viewer-profile"   # its own profile: opens at this size, never in a tab
        args = [browser, f"--app={uri}", f"--window-size={w},{h}", f"--window-position={x},{y}",
                f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check"]
        try:
            flags = 0x08000000 if sys.platform == "win32" else 0  # no console window
            subprocess.Popen(args, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError as exc:
            print(f"(couldn't open the app window: {exc})")
    import webbrowser
    return webbrowser.open(uri)


PANELS = [ChartPanel, ImagePanel]


# ====================================================================== showing things
class Shows:
    """Keeps what Wisp has shown (so the Chat widget can reopen it) and opens the right widget."""

    def __init__(self, manager):
        self.m = manager
        self.items = {}
        manager.reopen = self.reopen

    def show(self, payload):
        kind = payload.get("kind")
        sid = payload.get("id")
        if kind == "chat":
            self.m.show("chat")
            return
        if kind == "interactive" and "path" not in payload:
            try:
                payload["path"] = str(save_interactive(payload.pop("html", ""), payload.get("title", ""),
                                                       getattr(self.m.app, "accent", holo.ACCENT)))
            except OSError as exc:
                self.m.app.assistant.emit("error", L(f"Couldn't save the interactive: {exc}", f"无法保存：{exc}"))
                return
        self.items[sid] = payload
        if len(self.items) > 60:
            self.items.pop(next(iter(self.items)))
        self.reopen(sid)

    def reopen(self, sid):
        payload = self.items.get(sid)
        if not payload:
            return
        kind = payload["kind"]
        if kind == "interactive":
            open_interactive(payload["path"], self.m.app)
        elif kind in ("chart", "image"):
            # one chart / picture widget at a time: a new one replaces what's in it
            data = {k: v for k, v in payload.items() if k not in ("kind", "id")}
            self.m.show(kind, **data)
