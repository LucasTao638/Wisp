"""The Chat widget: the conversation as text, so you can read, select and copy anything Wisp said.

- Your messages and Wisp's replies (the spoken line, then any written details)
- Links are clickable; right-click anything to copy it
- A Copy button on each reply and on every code block
- Type to Wisp at the bottom (Enter sends)
- Charts, pictures and interactives Wisp showed appear as links that reopen them
"""
import re
import sys
import time
import tkinter as tk

import holo
import i18n
from panels import Panel

L = lambda en, zh: zh if i18n.is_zh() else en
URL = re.compile(r"(https?://[^\s<>\")\]]+[^\s<>\")\].,;:!?'])")
INLINE = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\s]+\)|https?://[^\s<>\")\]]+[^\s<>\")\].,;:!?'])")


class ChatPanel(Panel):
    kind = "chat"
    title = ("CHAT", "对话")
    size = (420, 540)
    min_size = (300, 260)
    typing = True
    default_on_top = False

    def build(self):
        f, A, s = self.f, self.accent, self.s
        b = self.body
        # status line + input at the bottom
        bottom = tk.Frame(b, bg=holo.PANEL)
        bottom.pack(side="bottom", fill="x")
        self.status = tk.Label(bottom, text="", bg=holo.PANEL, fg=holo.DIM, font=f["small"], anchor="w")
        self.status.pack(fill="x", pady=(4, 4))
        row = tk.Frame(bottom, bg=holo.PANEL_HI, highlightthickness=1,
                       highlightbackground=holo.mix(holo.PANEL, A, 0.35), highlightcolor=A)
        row.pack(fill="x", pady=(0, 2))
        self.entry = tk.Entry(row, bg=holo.PANEL_HI, fg=holo.TEXT, insertbackground=A, relief="flat", bd=0,
                              font=f["body"], highlightthickness=0)
        self.entry.pack(side="left", fill="x", expand=True, padx=(10, 4), ipady=int(7 * s))
        send = tk.Label(row, text="➤", bg=holo.PANEL_HI, fg=A, font=f["head"], cursor="hand2", padx=10)
        send.pack(side="right")
        send.bind("<Button-1>", lambda e: self.send())
        self.entry.bind("<Return>", lambda e: self.send())
        self._placeholder(True)
        self.entry.bind("<FocusIn>", lambda e: self._placeholder(False))
        self.entry.bind("<FocusOut>", lambda e: self._placeholder(not self.entry.get()))

        # the conversation
        self.text = t = tk.Text(b, bg=holo.PANEL, fg=holo.TEXT, wrap="word", bd=0, highlightthickness=0,
                                padx=4, pady=6, font=f["body"], cursor="arrow", spacing3=2,
                                selectbackground=holo.mix(holo.PANEL, A, 0.4), selectforeground=holo.TEXT,
                                insertwidth=0, exportselection=True)
        t.pack(side="top", fill="both", expand=True)
        mono = f["mono"]
        t.tag_config("who_you", foreground=holo.mix(holo.PANEL, A, 0.95), font=f["label"], spacing1=int(14 * s))
        t.tag_config("who_wisp", foreground=holo.mix(holo.PANEL, holo.TEXT, 0.6), font=f["label"], spacing1=int(14 * s))
        t.tag_config("you", foreground=holo.mix(A, "#ffffff", 0.55), lmargin1=0, lmargin2=0)
        t.tag_config("say", foreground=holo.TEXT, font=(f["body"].actual("family"), f["body"].actual("size"), "bold"))
        t.tag_config("body", foreground=holo.mix(holo.PANEL, holo.TEXT, 0.88))
        t.tag_config("bold", font=(f["body"].actual("family"), f["body"].actual("size"), "bold"))
        t.tag_config("head", font=f["head"], foreground=holo.TEXT, spacing1=int(6 * s))
        t.tag_config("bullet", lmargin1=int(6 * s), lmargin2=int(20 * s))
        t.tag_config("code", font=mono, background=holo.PANEL_HI, foreground=holo.mix(A, "#ffffff", 0.6))
        t.tag_config("codeblock", font=mono, background=holo.PANEL_HI, foreground=holo.mix(A, "#ffffff", 0.7),
                     lmargin1=int(8 * s), lmargin2=int(8 * s), rmargin=int(4 * s), spacing1=1, spacing3=1)
        t.tag_config("link", foreground=A, underline=True)
        t.tag_config("dim", foreground=holo.DIM, font=f["small"])
        t.tag_config("error", foreground=holo.RED)
        t.tag_config("alert", foreground=holo.AMBER)
        t.tag_bind("link", "<Enter>", lambda e: t.config(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.config(cursor="arrow"))
        # read-only, but selectable and copyable
        t.bind("<Key>", self._key)
        t.bind("<Button-3>", self._menu)
        if sys.platform == "darwin":       # Mac: right-click can arrive as Button-2
            t.bind("<Button-2>", self._menu)
        self._links = 0
        self._urls = {}
        self._turn = None          # the Wisp message being written for the current request
        self._load_history()

    # ---------- input ----------
    def _placeholder(self, on):
        hint = L("Type to Wisp…", "输入要对 Wisp 说的话…")
        if on and not self.entry.get():
            self.entry.insert(0, hint)
            self.entry.config(fg=holo.MUTED)
            self._ph = True
        elif not on and getattr(self, "_ph", False):
            self.entry.delete(0, "end")
            self.entry.config(fg=holo.TEXT)
            self._ph = False

    def send(self):
        if getattr(self, "_ph", False):
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self.app.assistant.submit(text)

    def _key(self, e):
        # allow copy / select all / moving around; block typing into the log
        if (e.state & 0x4 or e.state & 0x8 or e.state & 0x10) and e.keysym.lower() in ("c", "a", "insert"):
            if e.keysym.lower() == "a":
                self.text.tag_add("sel", "1.0", "end")
                return "break"
            return None
        if e.keysym in ("Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End"):
            return None
        return "break"

    def _menu(self, e):
        t = self.text
        menu = tk.Menu(self.win, tearoff=0, bg=holo.PANEL_HI, fg=holo.TEXT, activebackground=self.accent,
                       activeforeground=holo.ON_ACCENT, bd=0)
        link = self._link_at(f"@{e.x},{e.y}")
        if t.tag_ranges("sel"):
            menu.add_command(label=L("Copy", "复制"), command=lambda: self.copy(t.get("sel.first", "sel.last")))
        if link:
            menu.add_command(label=L("Copy link", "复制链接"), command=lambda: self.copy(link))
            menu.add_command(label=L("Open link", "打开链接"), command=lambda: self._open(link))
        menu.add_command(label=L("Copy everything", "复制全部"), command=lambda: self.copy(t.get("1.0", "end").strip()))
        menu.add_separator()
        menu.add_command(label=L("Clear", "清空"), command=self.clear)
        menu.tk_popup(e.x_root, e.y_root)

    def _link_at(self, index):
        for tag in self.text.tag_names(index):
            if tag.startswith("url:"):
                return self._urls.get(tag)
        return None

    def copy(self, text):
        self.win.clipboard_clear()
        self.win.clipboard_append(text)
        self.status.config(text="✓ " + L("Copied", "已复制"), fg=holo.GREEN)
        self.win.after(1500, self._restore_status)

    def _restore_status(self):
        if not self.closed:
            self.status.config(text=getattr(self, "_status_text", ""), fg=holo.DIM)

    def _open(self, url):
        if url.startswith("wisp-show:"):
            self.m.reopen(url[len("wisp-show:"):])
            return
        import webbrowser
        webbrowser.open(url)

    def clear(self):
        self.text.delete("1.0", "end")
        self._turn = None

    # ---------- messages ----------
    def _load_history(self):
        for kind, item in list(getattr(self.app, "log", []))[-80:]:
            self.on_event(kind, item, scroll=False)
        self.text.see("end")

    def _header(self, who):
        t = self.text
        if t.index("end-1c") != "1.0":
            t.insert("end", "\n")
        name = L("YOU", "你") if who == "you" else "WISP"
        t.insert("end", f"{holo.spaced(name)}   ", "who_" + who)
        t.insert("end", time.strftime("%H:%M"), ("who_" + who, "dim"))

    def _copy_button(self, get_text, label=None):
        btn = tk.Label(self.text, text=label or L("COPY", "复制"), bg=holo.PANEL, fg=holo.mix(holo.PANEL, self.accent, 0.8),
                       font=self.f["label"], cursor="hand2", padx=6)
        btn.bind("<Button-1>", lambda e: self.copy(get_text()))
        btn.bind("<Enter>", lambda e: btn.config(fg=self.accent))
        btn.bind("<Leave>", lambda e: btn.config(fg=holo.mix(holo.PANEL, self.accent, 0.8)))
        return btn

    def _start_wisp(self):
        t = self.text
        self._header("wisp")
        turn = {"say": "", "body": ""}
        btn = self._copy_button(lambda: "\n\n".join(x for x in (turn["say"], turn["body"]) if x).strip())
        t.insert("end", "  ")
        t.window_create("end", window=btn, align="baseline")
        t.insert("end", "\n")
        self._turn = turn
        return turn

    def on_event(self, kind, text, scroll=True):
        if self.closed or not isinstance(text, str) and kind != "show":
            return
        t = self.text
        if kind == "user":
            self._header("you")
            t.insert("end", "\n" + text + "\n", "you")
            self._turn = None
        elif kind == "say":
            turn = self._turn or self._start_wisp()
            if not turn["say"]:
                turn["say"] = text
                t.insert("end", text + "\n", "say")
        elif kind == "reply":
            body = (text or "").strip()
            turn = self._turn or (self._start_wisp() if body else None)
            if body and turn is not None and body != turn["say"]:
                turn["body"] = body
                self._markdown(body)
        elif kind == "show":
            turn = self._turn or self._start_wisp()
            label = {"chart": "▤", "image": "▣", "interactive": "✦"}.get(text.get("kind"), "▸")
            self._insert_link(f"{label}  {text.get('title') or L('Open', '打开')}", "wisp-show:" + text.get("id", ""))
            t.insert("end", "\n")
        elif kind == "error":
            self._header("wisp")
            t.insert("end", "\n" + text + "\n", "error")
            self._turn = None
        elif kind == "alert":
            self._header("wisp")
            t.insert("end", "\n" + text + "\n", "alert")
        elif kind == "info" and text and re.match(r"^(Stopped|已停止)", text):
            t.insert("end", text + "\n", "dim")
        elif kind == "tool" and not text.startswith("took "):
            self._set_status("› " + self.app._friendly_step(text))
            return
        elif kind == "status":
            words = {"listening": L("Listening…", "正在听…"), "thinking": L("Thinking…", "思考中…"),
                     "speaking": L("Speaking", "正在说")}
            self._set_status(words.get(text, ""))
            return
        else:
            return
        if scroll:
            t.see("end")

    def _set_status(self, text):
        self._status_text = text
        self.status.config(text=text, fg=holo.DIM)

    # ---------- light markdown ----------
    def _markdown(self, body):
        t = self.text
        lines = body.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]
            fence = re.match(r"^\s*```(\w*)\s*$", line)
            if fence:
                code = []
                i += 1
                while i < len(lines) and not re.match(r"^\s*```\s*$", lines[i]):
                    code.append(lines[i])
                    i += 1
                i += 1
                block = "\n".join(code)
                t.insert("end", block + "\n", "codeblock")
                btn = self._copy_button(lambda b=block: b, L("COPY CODE", "复制代码"))
                t.window_create("end", window=btn)
                t.insert("end", "\n")
                continue
            head = re.match(r"^\s*#{1,4}\s+(.*)", line)
            bullet = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)", line)
            if head:
                self._inline(head.group(1), ("head",))
            elif bullet:
                marker = re.match(r"^\s*(\d+[.)])", line)
                t.insert("end", (marker.group(1) + " " if marker else "•  "), ("bullet", "body"))
                self._inline(bullet.group(1), ("bullet", "body"))
            elif line.strip():
                self._inline(line, ("body",))
            t.insert("end", "\n")
            i += 1

    def _inline(self, text, base):
        t = self.text
        pos = 0
        for m in INLINE.finditer(text):
            if m.start() > pos:
                t.insert("end", text[pos:m.start()], base)
            tok = m.group(0)
            if tok.startswith("**"):
                t.insert("end", tok[2:-2], base + ("bold",))
            elif tok.startswith("`"):
                t.insert("end", tok[1:-1], base + ("code",))
            elif tok.startswith("["):
                label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", tok).groups()
                self._insert_link(label, url, base)
            else:
                self._insert_link(tok, tok, base)
            pos = m.end()
        if pos < len(text):
            t.insert("end", text[pos:], base)

    def _insert_link(self, label, url, base=()):
        self._links += 1
        tag = f"url:{self._links}"
        self._urls[tag] = url
        self.text.insert("end", label, base + ("link", tag))
        self.text.tag_bind(tag, "<Button-1>", lambda e, u=url: self._open(u))
