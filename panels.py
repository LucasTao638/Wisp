"""Floating widgets: small holographic windows you can place anywhere, instead of one full-screen HUD.

Widgets you add yourself (right-click the orb > Widgets): Chat, Clock, System.
Widgets Wisp opens when they help: a chart, a picture, an interactive explainer (see show_panels.py).

Every widget: drag it by its header, resize it from the bottom-right corner, pin it above other windows,
close it with the X. Where you put it (and whether it's open) is remembered.
"""
import sys
import time
import tkinter as tk

import holo
import i18n
from hud_draw import KEY, make_see_through

L = lambda en, zh: zh if i18n.is_zh() else en

HEADER = 34          # header height (before scaling)
INSET = 10           # gap between the frame and the content
CUT = 12             # size of the cut corners


class Panel:
    """A floating holographic widget. Subclasses fill self.body (a Frame) in build()."""

    kind = "panel"          # remembered under config["panels"][kind]
    title = ("WIDGET", "小部件")
    size = (360, 300)       # default size (before scaling)
    min_size = (220, 140)
    resizable = True
    persist_open = True     # reopen at startup if it was open when Wisp closed
    typing = False          # True if it has a text box (Mac: needs a normal window to get keyboard focus)
    default_on_top = True

    def __init__(self, manager, pid=None, **data):
        self.m, self.app = manager, manager.app
        self.pid = pid or self.kind
        self.data = data
        self.s = s = getattr(self.app, "s", 1.0)
        self.accent = getattr(self.app, "accent", holo.ACCENT)
        self.f = manager.fonts
        self.closed = False
        root = self.app.root
        self.win = win = tk.Toplevel(root, bg=KEY)
        self.native = sys.platform == "darwin" and self.typing
        if self.native:
            # Mac only gives keyboard focus to normal windows
            win.configure(bg=holo.PANEL)
            win.title("Wisp - " + L(*self.title).title())
        else:
            win.overrideredirect(True)
        saved = manager.saved(self.pid)
        self.on_top = saved.get("on_top", self.default_on_top)
        win.attributes("-topmost", self.on_top)
        w, h = int(self.size[0] * s), int(self.size[1] * s)
        geo = saved.get("geo") if self.pid == self.kind else None
        win.geometry(geo if geo and manager.on_screen(geo) else f"{w}x{h}+{manager.next_spot(w, h)}")
        bg = holo.PANEL if self.native else KEY
        self.c = c = tk.Canvas(win, bg=bg, highlightthickness=0, bd=0)
        c.place(x=0, y=0, relwidth=1, relheight=1)
        if not self.native:
            make_see_through(win, c)
        self.body = tk.Frame(win, bg=holo.PANEL, bd=0, highlightthickness=0)
        self._drag = None
        for seq, fn in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._motion),
                        ("<ButtonRelease-1>", self._release)):
            c.bind(seq, fn)
        c.bind("<Motion>", self._hover)
        win.bind("<Configure>", self._configured)
        win.bind("<Escape>", lambda e: self.close())
        self._size = None
        self.build()
        self._layout()

    # ---------- for subclasses ----------
    def build(self):
        pass

    def resized(self, w, h):
        """The content area changed size (w, h in pixels)."""

    def header_text(self):
        return L(*self.title)

    # ---------- frame ----------
    def _layout(self):
        self.win.update_idletasks()
        W, H = self.win.winfo_width(), self.win.winfo_height()
        if W < 10:
            W, H = int(self.size[0] * self.s), int(self.size[1] * self.s)
        self._size = (W, H)
        self._draw_frame(W, H)
        s = self.s
        top = (HEADER + 4) * s if not self.native else 8 * s
        pad = INSET * s
        bh = H - top - pad - (6 * s if self.resizable and not self.native else 0)
        self.body.place(x=pad, y=top, width=W - 2 * pad, height=max(10, bh))
        self.resized(int(W - 2 * pad), int(max(10, bh)))

    def _draw_frame(self, W, H):
        c, s, A = self.c, self.s, self.accent
        c.delete("frame")
        cut = CUT * s
        if not self.native:
            c.create_polygon(holo.chamfer(1, 1, W - 2, H - 2, cut), fill=holo.PANEL,
                             outline=holo.mix(holo.PANEL, A, 0.45), width=1, tags="frame")
            holo.brackets(c, 4 * s, 4 * s, W - 4 * s, H - 4 * s, A, size=10 * s, width=2, tag="frame",
                          corners="tr bl")
            # header
            hy = HEADER * s
            c.create_line(cut, hy, W - 14 * s, hy, fill=holo.mix(holo.PANEL, A, 0.22), tags="frame")
            c.create_rectangle(16 * s, hy / 2 - 3 * s, 22 * s, hy / 2 + 3 * s, fill=A, outline="", tags="frame")
            c.create_text(32 * s, hy / 2, text=holo.spaced(self.header_text()), anchor="w", font=self.f["label"],
                          fill=holo.mix(holo.PANEL, A, 0.85), tags=("frame", "title"))
            # buttons: pin, close
            self._buttons = {}
            x = W - 22 * s
            for name, glyph in (("close", "✕"), ("pin", "◆" if self.on_top else "◇")):
                col = holo.DIM if name == "close" else (A if self.on_top else holo.MUTED)
                item = c.create_text(x, hy / 2, text=glyph, font=self.f["small"], fill=col, tags=("frame", name))
                self._buttons[name] = (x - 11 * s, 0, x + 11 * s, hy)
                x -= 26 * s
            if self.resizable:
                for i in range(3):
                    o = (4 + i * 4) * s
                    c.create_line(W - 6 * s - o, H - 6 * s, W - 6 * s, H - 6 * s - o,
                                  fill=holo.mix(holo.PANEL, A, 0.4), tags="frame")
        else:
            c.create_rectangle(0, 0, W, 3 * s, fill=A, outline="", tags="frame")

    def set_title(self):
        self.c.itemconfig("title", text=holo.spaced(self.header_text()))

    # ---------- dragging, resizing, buttons ----------
    def _where(self, e):
        if self.native:
            return None
        s = self.s
        W, H = self._size or (self.win.winfo_width(), self.win.winfo_height())
        for name, (x1, y1, x2, y2) in getattr(self, "_buttons", {}).items():
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                return name
        if self.resizable and e.x > W - 18 * s and e.y > H - 18 * s:
            return "resize"
        if e.y <= HEADER * s:
            return "move"
        return None

    def _hover(self, e):
        where = self._where(e)
        cursor = {"resize": "bottom_right_corner" if sys.platform == "win32" else "sizing",
                  "move": "fleur", "close": "hand2", "pin": "hand2"}.get(where, "")
        try:
            self.c.configure(cursor=cursor)
        except tk.TclError:
            self.c.configure(cursor="")

    def _press(self, e):
        where = self._where(e)
        self._drag = (where, e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(),
                      self.win.winfo_width(), self.win.winfo_height()) if where in ("move", "resize") else None
        self._pressed = where

    def _motion(self, e):
        if not self._drag:
            return
        where, x0, y0, wx, wy, ww, wh = self._drag
        dx, dy = e.x_root - x0, e.y_root - y0
        if where == "move":
            self.win.geometry(f"+{wx + dx}+{wy + dy}")
        else:
            mw, mh = int(self.min_size[0] * self.s), int(self.min_size[1] * self.s)
            self.win.geometry(f"{max(mw, ww + dx)}x{max(mh, wh + dy)}")

    def _release(self, e):
        where = self._where(e)
        if self._drag:
            self._drag = None
            self.m.remember(self)
        elif where == self._pressed == "close":
            self.close()
        elif where == self._pressed == "pin":
            self.set_on_top(not self.on_top)
        self._pressed = None

    def _configured(self, e):
        if e.widget is not self.win:
            return
        size = (self.win.winfo_width(), self.win.winfo_height())
        if size != self._size and size[0] > 10:
            self._layout()

    def set_on_top(self, on):
        self.on_top = on
        self.win.attributes("-topmost", on)
        self._draw_frame(*self._size)
        self.m.remember(self)

    def show(self):
        self.win.deiconify()
        self.win.lift()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.m.remember(self, open_=False)
        self.m.forget(self)
        self.on_close()
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def on_close(self):
        pass

    def on_event(self, kind, text):
        """Wisp events (user / say / reply / tool / status ...), for widgets that care."""


class PanelManager:
    """Opens, closes and remembers widgets."""

    def __init__(self, app):
        self.app = app
        self.open = {}               # pid -> Panel
        self.fonts = holo.fonts(app.root, getattr(app, "s", 1.0) * 0.95)
        self.kinds = {}
        self._spot = 0

    def register(self, cls):
        self.kinds[cls.kind] = cls

    # ----- config -----
    def _cfg(self):
        return self.app.cfg.setdefault("panels", {})

    def saved(self, pid):
        return dict(self._cfg().get(pid, {}))

    def remember(self, panel, open_=True):
        if panel.pid != panel.kind:      # one-off widgets (a chart, a picture) aren't remembered
            return
        try:
            geo = panel.win.geometry()
        except tk.TclError:
            return
        entry = {"geo": geo, "open": open_ and panel.persist_open, "on_top": panel.on_top}
        self._cfg()[panel.pid] = entry
        try:
            import ui_kit
            ui_kit.save_config({"panels": self._cfg()})
        except Exception as exc:
            print(f"(couldn't save widget layout: {exc})")

    def on_screen(self, geo):
        try:
            size, x, y = geo.split("+")[0], int(geo.split("+")[1]), int(geo.split("+")[2])
            return -50 < x < self.app.root.winfo_screenwidth() - 60 and 0 <= y < self.app.root.winfo_screenheight() - 40 \
                and "x" in size
        except (ValueError, IndexError):
            return False

    def next_spot(self, w, h):
        """Somewhere sensible for a new widget: stacked to the left of the orb, cascading."""
        try:
            _, _, right, bottom = self.app._work_area()
        except Exception:
            right, bottom = self.app.root.winfo_screenwidth(), self.app.root.winfo_screenheight() - 48
        s = getattr(self.app, "s", 1.0)
        k = self._spot % 5
        self._spot += 1
        x = right - w - int((300 + k * 28) * s)
        y = max(int(20 * s), bottom - h - int((120 + k * 28) * s))
        return f"{max(8, x)}+{y}"

    # ----- open / close -----
    def show(self, kind, pid=None, **data):
        """Open a widget (or bring it to the front and update it if it's already open)."""
        pid = pid or kind
        panel = self.open.get(pid)
        if panel and not panel.closed:
            panel.show()
            if data:
                panel.update(**data) if hasattr(panel, "update") else None
            return panel
        cls = self.kinds.get(kind)
        if cls is None:
            return None
        try:
            panel = cls(self, pid=pid, **data)
        except Exception as exc:
            import traceback
            print("(couldn't open widget)\n" + traceback.format_exc())
            self.app.assistant.emit("error", L(f"Couldn't open that widget: {exc}", f"无法打开这个小部件：{exc}"))
            return None
        self.open[pid] = panel
        self.remember(panel)
        return panel

    def toggle(self, kind):
        panel = self.open.get(kind)
        if panel and not panel.closed:
            panel.close()
        else:
            self.show(kind)

    def is_open(self, kind):
        panel = self.open.get(kind)
        return bool(panel and not panel.closed)

    def forget(self, panel):
        if self.open.get(panel.pid) is panel:
            del self.open[panel.pid]

    def restore(self):
        """Reopen the widgets that were open last time."""
        for pid, entry in list(self._cfg().items()):
            if entry.get("open") and pid in self.kinds:
                self.show(pid)

    def on_event(self, kind, text):
        for panel in list(self.open.values()):
            if not panel.closed:
                try:
                    panel.on_event(kind, text)
                except Exception as exc:
                    print(f"(widget error: {exc})")

    def windows(self):
        return [p.win for p in self.open.values() if not p.closed]

    def handles(self):
        out = set()
        for w in self.windows():
            try:
                out.add(w.winfo_id())
                out.add(int(w.wm_frame(), 16))
            except (ValueError, tk.TclError):
                pass
        return out

    def hide_all(self):
        self._hidden = [p for p in self.open.values() if not p.closed]
        for p in self._hidden:
            p.win.withdraw()

    def show_all(self):
        for p in getattr(self, "_hidden", []):
            if not p.closed:
                p.win.deiconify()
        self._hidden = []

    def close_all(self):
        for panel in list(self.open.values()):
            panel.closed = True
            try:
                panel.win.destroy()
            except tk.TclError:
                pass
        self.open.clear()


# ====================================================================== simple widgets
class ClockPanel(Panel):
    """Time, date, greeting, the next timer and today's focus time (what the HUD's corner used to show)."""

    kind = "clock"
    title = ("CLOCK", "时钟")
    size = (300, 170)
    min_size = (220, 140)

    def build(self):
        self.cv = tk.Canvas(self.body, bg=holo.PANEL, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self._tick()

    def resized(self, w, h):
        self._draw()

    def _tick(self):
        if self.closed:
            return
        self._draw()
        self.win.after(1000, self._tick)

    def _draw(self):
        import focus
        c, s, A, f = self.cv, self.s, self.accent, self.f
        c.delete("all")
        w = max(c.winfo_width(), int(self.size[0] * s) - 20)
        hm = c.create_text(4 * s, 34 * s, text=time.strftime("%H:%M"), anchor="w", font=f["big"], fill=A)
        right = (c.bbox(hm) or (0, 0, 90 * s, 0))[2]
        c.create_text(right + 4 * s, 44 * s, text=time.strftime("%S"), anchor="w", font=f["mono"],
                      fill=holo.mix(holo.PANEL, A, 0.6))
        c.create_text(4 * s, 70 * s, text=time.strftime("%A %d %B").upper(), anchor="w", font=f["label"],
                      fill=holo.mix(holo.PANEL, holo.TEXT, 0.85))
        lines = []
        try:
            nxt = self.app.assistant.next_timer()
            if nxt:
                lines.append(("⏱  " + nxt, A))
        except Exception:
            pass
        try:
            session = focus.session_text()
            if session:
                lines.append(("◉  " + session, holo.AMBER))
            minutes = int(focus.focus_minutes_today())
            if minutes:
                lines.append((L(f"Focused {minutes} min today", f"今天专注 {minutes} 分钟"), holo.DIM))
        except Exception:
            pass
        if not lines:
            hour = time.localtime().tm_hour
            greet = L("Good morning", "早上好") if hour < 12 else L("Good afternoon", "下午好") if hour < 18 \
                else L("Good evening", "晚上好")
            name = self.app.cfg.get("user_name")
            lines.append((greet + (", " + name if name else "") + ".", holo.DIM))
        y = 96 * s
        for text, colour in lines[:3]:
            c.create_text(4 * s, y, text=text, anchor="w", font=f["small"], fill=colour)
            y += 20 * s


class SystemPanel(Panel):
    """CPU, memory and battery gauges."""

    kind = "system"
    title = ("SYSTEM", "系统")
    size = (300, 190)
    min_size = (220, 170)

    def build(self):
        import sysstats
        self.stats = sysstats.SystemStats()
        self.cv = tk.Canvas(self.body, bg=holo.PANEL, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self._tick()

    def resized(self, w, h):
        self._draw()

    def _tick(self):
        if self.closed:
            return
        self.stats.update()
        self._draw()
        self.win.after(1500, self._tick)

    def _draw(self):
        from hud_draw import gauge
        c, s = self.cv, self.s
        c.delete("all")
        w = max(c.winfo_width(), int(self.size[0] * s) - 20)
        st = self.stats
        battery = L("BATTERY", "电池") + (L(" · CHARGING", " · 充电中") if st.charging and st.battery is not None else "")
        rows = ((L("CPU", "处理器"), st.cpu, False), (L("MEMORY", "内存"), st.mem, False), (battery, st.battery, True))
        for i, (label, val, good) in enumerate(rows):
            gauge(c, 4 * s, (22 + i * 50) * s, w - 8 * s, s, label, val, self.accent, holo.PANEL,
                  self.f["head"], self.f["small"], high_is_good=good)


def register_all(manager):
    manager.register(ClockPanel)
    manager.register(SystemPanel)
    import chat_panel
    import show_panels
    manager.register(chat_panel.ChatPanel)
    for cls in show_panels.PANELS:
        manager.register(cls)
