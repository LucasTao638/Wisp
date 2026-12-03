"""Settings window: everything in config.json, with switches and dropdowns instead of editing a file."""
import sys
import threading
import tkinter as tk

import autostart
import claude_setup
import credentials
import holo
import i18n
import telemetry
import ui_kit as ui
from app_info import APP_NAME, VERSION
from i18n import L

def models():
    return [("", L("Default", "默认")),
            ("sonnet", L("Sonnet - fast, smart (recommended)", "Sonnet - 快速、聪明（推荐）")),
            ("haiku", L("Haiku - fastest, cheapest", "Haiku - 最快、最便宜")),
            ("opus", L("Opus - smartest, slowest, most expensive", "Opus - 最聪明、最慢、最贵"))]


SECTION_ICONS = {"Language": "文", "Claude": "◈", "Brain": "◈", "You": "◉", "Voice": "◖", "Listening": "◍", "Look": "◐",
                 "System": "▣", "Feedback": "✎", "Updates": "⟳"}


def personalities():
    return [("butler", L("Composed butler - calm, polite, dry wit", "沉稳管家 - 冷静、礼貌、含蓄幽默")),
            ("friendly", L("Friendly - casual and relaxed", "亲切 - 随和、轻松"))]


VOICE_KEYS = ("voice_engine", "edge_voice", "edge_rate", "edge_pitch", "voice_style", "stream_voice",
              "fish_voice_id", "fish_model", "fish_ai_effect")


def check_gemini_key(key):
    """Ask Google whether the Gemini key works. Returns (ok, message)."""
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                 headers={"x-goog-api-key": key})
    ctx = None
    try:
        import certifi
        import ssl
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    try:
        with urllib.request.urlopen(req, timeout=15, context=ctx) as res:
            json.loads(res.read() or b"{}")
        return True, L("Key works. Choose Live as the voice mode to use it.", "密钥可用。把语音模式选为“实时”即可使用。")
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            return False, L("Google rejected that key. Check you copied all of it.", "Google 拒绝了这个密钥，请检查是否完整复制。")
        return True, L(f"(Couldn't fully check it - Google replied {e.code}.)", f"（无法完全验证，Google 返回 {e.code}。）")
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, L("Couldn't reach Google. Check your internet connection.", "无法连接 Google，请检查网络。")


def check_fish_key(key):
    """Ask Fish Audio whether the key works. Returns (ok, message)."""
    import json
    import urllib.error
    import urllib.request
    req = urllib.request.Request("https://api.fish.audio/model?page_size=1&self=true",
                                 headers={"Authorization": f"Bearer {key}"})
    ctx = None
    try:
        import certifi
        import ssl
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    try:
        with urllib.request.urlopen(req, timeout=15, context=ctx) as res:
            json.loads(res.read() or b"{}")
        return True, L("Key works.", "密钥可用。")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, L("Fish Audio rejected that key. Check you copied all of it.",
                            "Fish Audio 拒绝了这个密钥，请检查是否完整复制。")
        return True, L(f"(Couldn't fully check it - Fish Audio replied {e.code}. Use Test to be sure.)",
                       f"（无法完全验证，Fish Audio 返回 {e.code}。请用“测试”确认。）")
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, L("Couldn't reach Fish Audio. Check your internet connection.",
                        "无法连接 Fish Audio，请检查网络。")


class SettingsWindow:
    """Two columns: a list of sections on the left, the chosen section's settings on the right."""
    WIDTH, HEIGHT, SIDEBAR = 860, 660, 210

    def __init__(self, app):
        self.app = app
        self.cfg = ui.load_config()
        self.accent = self.cfg.get("accent_colour", "#38d6ff")
        self.changes = {}
        self.needs_restart = False
        win = self.win = tk.Toplevel(app.root, bg=ui.BG)
        win.title(L(f"{APP_NAME} settings", f"{APP_NAME} 设置"))
        win.geometry(f"{self.WIDTH}x{self.HEIGHT}")
        win.minsize(760, 520)
        holo.dark_titlebar(win)
        self.f = ui.fonts(win)

        holo.Header(win, L("Settings", "设置"), L("WISP // CONFIGURATION", "WISP // 设置"), self.accent, self.f,
                    width=self.WIDTH, height=74, right_text=f"v{VERSION}").pack(fill="x")

        # bottom bar: status message, Cancel, Save
        bottom = tk.Frame(win, bg=ui.BG)
        bottom.pack(fill="x", side="bottom", padx=24, pady=(10, 14))
        line = tk.Canvas(win, height=2, bg=ui.BG, highlightthickness=0)
        line.pack(fill="x", side="bottom")
        line.create_line(0, 1, 4000, 1, fill=holo.LINE)
        self.status = tk.Label(bottom, text="", bg=ui.BG, fg=ui.DIM, font=self.f["small"])
        self.status.pack(side="left")
        self.save_btn = holo.Button(bottom, L("Save", "保存"), self.save, kind="primary", font=self.f["head"],
                                    accent=self.accent, padx=22, pady=8)
        self.save_btn.pack(side="right")
        holo.Button(bottom, L("Cancel", "取消"), win.destroy, font=self.f["body"], accent=self.accent,
                    padx=16, pady=7).pack(side="right", padx=10)

        # middle: sidebar | content
        middle = tk.Frame(win, bg=ui.BG)
        middle.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(middle, bg=holo.PANEL, width=self.SIDEBAR)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        edge = tk.Canvas(middle, width=2, bg=ui.BG, highlightthickness=0)
        edge.pack(side="left", fill="y")
        edge.create_line(1, 0, 1, 4000, fill=holo.LINE)
        self.scroll = holo.ScrollArea(middle, self.WIDTH - self.SIDEBAR - 24, accent=self.accent)
        win.bind("<MouseWheel>", lambda e: self.scroll.scroll(int(-e.delta / 120)))

        self.pages = []      # (title, frame)
        self.page_root = self.scroll.body
        self.body = self.page_root
        self.build()
        self.nav_items = []
        tk.Label(self.sidebar, text=L("SECTIONS", "分类"), bg=holo.PANEL, fg=holo.MUTED, font=self.f["label"],
                 anchor="w").pack(fill="x", padx=18, pady=(16, 8))
        for i, (title, _frame) in enumerate(self.pages):
            self._nav_item(i, title)
        self.show_page(0)

    # ---------- sidebar ----------
    def _nav_item(self, i, title):
        c = tk.Canvas(self.sidebar, height=36, bg=holo.PANEL, highlightthickness=0, cursor="hand2",
                      width=self.SIDEBAR)
        c.pack(fill="x")
        c.bind("<ButtonRelease-1>", lambda e: self.show_page(i))
        c.bind("<Enter>", lambda e: self._draw_nav(i, hover=True))
        c.bind("<Leave>", lambda e: self._draw_nav(i))
        self.nav_items.append((c, title))

    def _draw_nav(self, i, hover=False):
        c, title = self.nav_items[i]
        c.delete("all")
        on = i == self.current
        a = self.accent
        if on:
            c.create_polygon(holo.chamfer(10, 3, self.SIDEBAR - 12, 33, 6, "tr bl"),
                             fill=holo.mix(holo.PANEL, a, 0.14), outline=holo.mix(holo.PANEL, a, 0.5))
            c.create_line(10, 8, 10, 28, fill=a, width=3)
        elif hover:
            c.create_polygon(holo.chamfer(10, 3, self.SIDEBAR - 12, 33, 6, "tr bl"),
                             fill=holo.PANEL_HI, outline="")
        c.create_text(26, 18, text=f"{i + 1:02d}", anchor="w", font=self.f["label"],
                      fill=a if on else holo.MUTED)
        c.create_text(54, 18, text=title, anchor="w", font=self.f["head"] if on else self.f["body"],
                      fill=ui.TEXT if on or hover else ui.DIM)

    def show_page(self, i):
        self.current = i
        for k, (_title, frame) in enumerate(self.pages):
            if k == i:
                frame.pack(fill="x")
            else:
                frame.pack_forget()
        for k in range(len(self.nav_items)):
            self._draw_nav(k)
        try:
            self.scroll.canvas.yview_moveto(0)
        except Exception:
            pass

    # ---------- layout helpers ----------
    def section(self, title):
        """Start a new page. Everything added until the next section() goes on it."""
        frame = tk.Frame(self.page_root, bg=ui.BG)
        self.pages.append((title, frame))
        self.body = frame
        n = len(self.pages)
        head = tk.Frame(frame, bg=ui.BG)
        head.pack(fill="x", padx=24, pady=(22, 10))
        tk.Label(head, text=f"{n:02d} // " + holo.spaced(title), bg=ui.BG, fg=holo.mix(ui.BG, self.accent, 0.85),
                 font=self.f["label"], anchor="w").pack(fill="x")
        tk.Label(head, text=title, bg=ui.BG, fg=ui.TEXT, font=self.f["title"], anchor="w").pack(fill="x", pady=(2, 0))

    def row(self, label, hint=None):
        card = holo.Card(self.body, accent=self.accent, padx=16, pady=11)
        card.pack(fill="x", padx=24, pady=4)
        left = tk.Frame(card, bg=ui.CARD)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=label, bg=ui.CARD, fg=ui.TEXT, font=self.f["body"], anchor="w").pack(fill="x")
        if hint:
            tk.Label(left, text=hint, bg=ui.CARD, fg=ui.DIM, font=self.f["small"], anchor="w", justify="left",
                     wraplength=300).pack(fill="x", pady=(2, 0))
        right = tk.Frame(card, bg=ui.CARD)
        right.pack(side="right", padx=(12, 0))
        return right

    def switch(self, parent, key, default, restart=False, on_change=None):
        def changed(v):
            self.changes[key] = v
            if restart:
                self.needs_restart = True
            if on_change:
                on_change(v)
        s = holo.Switch(parent, self.cfg.get(key, default), changed, self.accent)
        s.pack()
        return s

    def dropdown(self, parent, key, options, default, restart=False):
        dd = holo.Dropdown(parent, options, self.cfg.get(key, default),
                           command=lambda code: self._set(key, code, restart), font=self.f["small"],
                           accent=self.accent, width=210)
        dd.pack()
        return dd

    def text(self, parent, key, default="", width=22, restart=False):
        e = holo.entry(parent, self.cfg.get(key, default), width=width, font=self.f["body"], accent=self.accent)
        e.pack(ipady=4)
        e.bind("<KeyRelease>", lambda ev: self._set(key, e.get().strip(), restart))
        return e

    def slider(self, parent, key, default, lo, hi, res, restart=False, fmt=None):
        value = self.cfg.get(key, default)
        if fmt == "percent":  # "+8%" <-> 8
            value = int(str(value).replace("%", "") or 0)
        s = holo.Slider(parent, value, lo, hi, res, accent=self.accent, font=self.f["mono"], fmt=fmt,
                        command=lambda v: self._set(key, (f"{int(float(v)):+d}%" if fmt == "percent" else float(v)),
                                                    restart))
        s.pack()

    def _set(self, key, value, restart=False):
        self.changes[key] = value
        if restart:
            self.needs_restart = True

    # ---------- the settings ----------
    def build(self):
        self.section(L("Language", "语言"))
        r = self.row(L("Language", "语言"), L("What you speak and how Wisp answers. Also switches the voice and "
                                              "speech recognition to suit. Needs a restart.",
                                              "你说的语言和 Wisp 回答的语言，同时切换合适的声音和语音识别。需要重启。"))
        self.language_dropdown(r)

        self.section(L("Brain", "大脑"))
        r = self.row(L("Wisp's brain", "Wisp 的大脑"),
                     L("Claude (Anthropic, pay as you go) or Codex (OpenAI - works with a free ChatGPT account).",
                       "Claude（Anthropic，按用量付费）或 Codex（OpenAI，免费 ChatGPT 账户即可）。"))
        self.dropdown(r, "brain", [("claude", "Claude"), ("codex", L("Codex (ChatGPT)", "Codex（ChatGPT）"))],
                      "claude", restart=True)
        import codex_setup
        codex_setup.status_card(self.body, self.f, self.accent).pack(fill="x", padx=24, pady=4)
        r = self.row(L("Anthropic API key", "Anthropic API 密钥"),
                     L(f"Currently: {credentials.masked()}. Stored encrypted on this computer.",
                       f"当前：{credentials.masked()}。加密保存在本机。"))
        btns = tk.Frame(r, bg=ui.CARD)
        btns.pack()
        self.button(btns, L("Change", "更改"), self.change_key).pack(side="left")
        if credentials.has_api_key():
            self.button(btns, L("Remove", "删除"), self.remove_key, danger=True).pack(side="left", padx=(6, 0))
        self.key_area = tk.Frame(self.body, bg=ui.BG)
        self.key_area.pack(fill="x", padx=24)
        claude_setup.status_card(self.body, self.f, self.accent, credentials.load_api_key).pack(
            fill="x", padx=24, pady=4)
        r = self.row(L("Claude model", "Claude 模型"), L("Which Claude model answers you (when Claude is the brain).",
                                                        "Claude 作为大脑时，由哪个模型回答你。"))
        self.dropdown(r, "model", models(), "sonnet", restart=True)

        self.section(L("You", "你"))
        r = self.row(L("Your name", "你的名字"), L("Used in greetings and the HUD.", "用于问候和全屏界面。"))
        self.text(r, "user_name")
        r = self.row(L("Personality", "性格"), L("How Wisp talks to you.", "Wisp 和你说话的方式。"))
        self.dropdown(r, "personality", personalities(), "butler", restart=True)

        self.section(L("Voice", "声音"))
        self.live_settings()
        r = self.row(L("Classic voice", "经典模式声音"))
        voices = ui.VOICES_ZH + ui.VOICES + ui.VOICES_MORE if i18n.is_zh() else ui.VOICES + ui.VOICES_MORE + ui.VOICES_ZH
        self.voice_var = self.dropdown(r, "edge_voice", voices, voices[0][0])
        r = self.row(L("Voice style", "声音风格"),
                     L("Composed AI: a little deeper and slower, with a subtle synthetic edge. "
                       "Natural: sounds most like a real person.",
                       "沉稳 AI：稍低沉、稍慢，带一点合成质感。自然：最像真人。"))
        self.dropdown(r, "voice_style", [("ai", L("Composed AI", "沉稳 AI")), ("natural", L("Natural", "自然"))],
                      "ai")
        r = self.row(L("Hear it", "试听"), L("Plays a sample with the voice and speed above.", "用上面的声音和语速播放一段示例。"))
        self.button(r, L("▶  Preview", "▶  试听"), self.preview).pack()
        r = self.row(L("Speaking speed", "语速"))
        self.slider(r, "edge_rate", "+8%", -30, 40, 2, fmt="percent")
        r = self.row(L("Start talking sooner", "更快开口"),
                     L("Wisp starts speaking at the first sentence, while the rest is still being written and "
                       "the voice is still downloading. Turn off if speech ever stutters.",
                       "第一句话写好、声音还在下载时就开始说。如果声音卡顿可以关闭。"))
        self.switch(r, "stream_voice", True)
        r = self.row(L("Speak replies out loud", "朗读回复"), L("Off = replies are shown but not spoken.", "关闭后只显示回复，不朗读。"))
        self.switch(r, "speak_replies", True, restart=True)
        self.fish_settings()

        self.section(L("Listening", "聆听"))
        r = self.row(L("Wake phrase", "唤醒词"),
                     L("Say it to start talking. Detected on your computer; nothing is sent until you say it.",
                       "说出它即可开始对话。在本机检测，说出之前不会发送任何内容。唤醒词目前只有英文。"))
        wake_words = [(c, lab if c else L(lab, "关闭（使用快捷键或点击光球）")) for c, lab in ui.WAKE_WORDS]
        self.dropdown(r, "wake_word", wake_words, "hey_jarvis", restart=True)
        r = self.row(L("Wake phrase sensitivity", "唤醒灵敏度"),
                     L("Lower = hears you more easily; higher = fewer false alarms.", "越低越容易听到你；越高误唤醒越少。"))
        self.slider(r, "wake_sensitivity", 0.5, 0.3, 0.8, 0.05, restart=True)
        r = self.row(L("Listen for my answer after a question", "提问后自动聆听回答"),
                     L("Wisp only listens again when it asks you something. When a task is done, it stops and waits "
                       "for the wake phrase.", "只有 Wisp 向你提问时才会再次聆听。任务完成后就停下，等你说唤醒词。"))
        self.switch(r, "follow_up_listening", True)
        r = self.row(L("Push-to-talk key", "按住说话键"), L("e.g. f9, alt_r (Right Alt / Option), ctrl+alt+t",
                                                         "例如 f9、alt_r（右 Alt / Option）、ctrl+alt+t"))
        self.text(r, "talk_key", "f9", width=10, restart=True)

        r = self.row(L("Ignore talk that isn't for Wisp", "忽略不是对 Wisp 说的话"),
                     L("While it listens for your answer, Wisp ignores speech that's much quieter than you usually "
                       "are at the mic, and stays silent if what it heard was clearly said to someone else.",
                       "等你回答时，比你平时对着麦克风说话明显更小声的话会被忽略；"
                       "如果听到的明显是对别人说的，Wisp 会保持安静。"))
        self.switch(r, "follow_up_check", True)
        r = self.row(L("I use headphones", "我戴耳机"),
                     L("Then you can just start talking while Wisp is speaking to interrupt it. "
                       "(Leave off with speakers: Wisp would hear itself.)",
                       "这样 Wisp 说话时你直接开口就能打断它。（用扬声器时请关闭，否则 Wisp 会听到自己。）"))
        self.switch(r, "headphones_mode", False)
        r = self.row(L("Talking over Wisp interrupts it", "说话时打断 Wisp"),
                     L("A new spoken request stops the current one. Off = it waits its turn.",
                       "新的语音请求会停止当前任务。关闭后会排队等待。"))
        self.switch(r, "talking_interrupts", True)
        r = self.row(L("Wait if I sound unfinished", "我没说完时继续等"),
                     L("Keeps listening after “…and” or “um”.", "听到“然后”“嗯”之类时继续听。"))
        self.switch(r, "wait_for_unfinished", True, restart=True)
        r = self.row(L("Pause that means I've finished", "多长的停顿算说完"), L("Seconds of quiet.", "安静的秒数。"))
        self.slider(r, "finished_talking_pause", 1.2, 0.6, 3.0, 0.1, restart=True)

        self.section(L("Look", "外观"))
        r = self.row(L("Colour", "颜色"))
        swatches = tk.Frame(r, bg=ui.CARD)
        swatches.pack()
        self.swatch_widgets = []
        for colour in ui.ACCENTS:
            c = tk.Canvas(swatches, width=27, height=27, bg=ui.CARD, highlightthickness=0, cursor="hand2")
            c.pack(side="left", padx=2)
            c.bind("<ButtonRelease-1>", lambda e, col=colour: self.pick_colour(col))
            self.swatch_widgets.append((c, colour))
        self.pick_colour(self.cfg.get("accent_colour", ui.ACCENTS[0]), initial=True)
        r = self.row(L("When you talk to Wisp", "和 Wisp 对话时"))
        self.dropdown(r, "talk_view", [("widget", L("Show the side widget", "显示侧边小窗")),
                                       ("orb", L("Just the orb", "只显示光球"))], "widget")
        r = self.row(L("Widgets", "小部件"),
                     L("Add the Chat, Clock and System widgets from the orb's right-click menu. Wisp opens charts, "
                       "pictures and interactive explainers by itself when they help.",
                       "在光球的右键菜单里添加对话、时钟和系统小部件。需要时，Wisp 会自己打开图表、图片和互动讲解。"))
        r = self.row(L("Open the chat when there's something to copy", "有可复制的内容时打开对话"),
                     L("Links, code or a long answer open the Chat widget, so you can copy them.",
                       "回复里有链接、代码或较长内容时打开对话小部件，方便复制。"))
        self.switch(r, "auto_open_chat", True)
        r = self.row(L("Show / hide shortcut", "显示 / 隐藏快捷键"))
        self.text(r, "show_hide_key", "ctrl+shift+space", width=18, restart=True)
        r = self.row(L("Chat widget shortcut", "对话小部件快捷键"))
        self.text(r, "hud_key", "ctrl+shift+j", width=18, restart=True)

        self.section(L("Phone", "手机"))
        r = self.row(L("Phone app, notifications, Android", "手机应用、通知、安卓"),
                     L("Pair your phone with a QR code, use it away from home, get notifications on it, "
                       "and let Wisp control an Android phone.",
                       "用二维码配对手机，在外面也能用，接收通知，还能让 Wisp 控制安卓手机。"))
        self.button(r, L("Open…", "打开……"), lambda: self.app.show_phone_window()).pack()
        r = self.row(L("Phone can see & control the screen", "手机可以查看和控制屏幕"),
                     L("The live screen view in the phone app.", "手机应用中的实时屏幕。"))
        self.switch(r, "phone_screen", True)
        r = self.row(L("Say something when a task takes a while", "任务较久时说一声"),
                     L("A short “Give me a moment” - only for longer tasks, and not more than every few minutes.",
                       "简短的“稍等一下”——只在任务较久时说，而且几分钟最多一次。"))
        self.switch(r, "long_task_ack", True)
        r = self.row(L("Answer as soon as I've clearly finished", "我说完就立刻回答"),
                     L("After a short pause, if what you said is a complete sentence.", "短暂停顿后，如果你说的是完整的一句话。"))
        self.switch(r, "quick_finish", True, restart=True)

        self.section(L("System", "系统"))
        if sys.platform in ("win32", "darwin"):
            r = self.row(L(f"Start {APP_NAME} when I log in", f"登录时自动启动 {APP_NAME}"), L("Starts hidden.", "启动后隐藏。"))
            holo.Switch(r, autostart.is_enabled(), lambda v: autostart.set_enabled(v), self.accent).pack()
        r = self.row(L("Share anonymous usage stats", "分享匿名使用统计"),
                     L("Helps the developer improve Wisp. Never includes what you say, files or your location.",
                       "帮助开发者改进 Wisp。绝不包含你说的话、文件或你的位置。"))
        self.switch(r, "share_usage_stats", True)
        self.button(self.body, L("What's sent? (PRIVACY.md)  ↗", "会发送什么？（PRIVACY.md）  ↗"),
                    lambda: ui.open_file(ui.ROOT / "PRIVACY.md")).pack(anchor="w", padx=24, pady=(6, 0))
        if sys.platform in ("win32", "darwin"):
            r = self.row(L(f"Uninstall {APP_NAME}", f"卸载 {APP_NAME}"),
                         L("Removes Wisp. You can choose to keep your settings and memory.",
                           "移除 Wisp。可以选择保留你的设置和记忆。"))
            self.button(r, L("Uninstall…", "卸载……"), self.uninstall, danger=True).pack()

        self.section(L("Feedback", "反馈"))
        r = self.row(L("Suggest an improvement or report a problem", "提出改进建议或报告问题"),
                     L("Goes straight to the developer. You can also just say “I have a suggestion: …”.",
                       "直接发送给开发者。也可以直接说“我有个建议：……”。"))
        self.button(r, L("Send feedback", "发送反馈"), self.open_feedback).pack()

        self.section(L("Updates", "更新"))
        r = self.row(f"{APP_NAME} {VERSION}", L("Checks for new versions automatically twice a day.", "每天自动检查两次新版本。"))
        self.button(r, L("Check now", "立即检查"), self.check_updates).pack()
        self.update_label = tk.Label(self.body, text="", bg=ui.BG, fg=ui.DIM, font=self.f["small"], anchor="w",
                                     wraplength=540, justify="left")
        self.update_label.pack(fill="x", padx=24)
        tk.Frame(self.body, bg=ui.BG, height=20).pack()

    def language_dropdown(self, parent):
        options = list(i18n.LANGUAGES.items())

        def picked(code):
            if code == self.cfg.get("language", "en") and "language" not in self.changes:
                return
            self.changes.update(i18n.LANGUAGE_DEFAULTS[code])
            self.changes["language"] = code
            self.needs_restart = True
            if hasattr(self, "voice_var"):
                self.voice_var.pick(self.changes["edge_voice"], notify=False)
            self.status.config(text=L("Restart to switch language.", "重启后切换语言。"), fg=self.accent)
        holo.Dropdown(parent, options, self.cfg.get("language", "en"), command=picked, font=self.f["small"],
                      accent=self.accent, width=210).pack()

    def button(self, parent, text, command, danger=False):
        return holo.Button(parent, text, command, kind="danger" if danger else "ghost", font=self.f["small"],
                           accent=self.accent)

    def open_feedback(self):
        show = getattr(self.app, "show_feedback", None)
        if show:
            show()
        else:
            import feedback
            feedback.FeedbackWindow(self.win, "", self.accent)

    # ---------- actions ----------
    def pick_colour(self, colour, initial=False):
        for c, col in self.swatch_widgets:
            c.delete("all")
            chosen = col == colour
            c.create_polygon(holo.chamfer(4, 4, 22, 22, 4), fill=col, outline="")
            if chosen:
                holo.brackets(c, 1, 1, 25, 25, "#ffffff", size=6, width=2)
        if not initial:
            self._set("accent_colour", colour, restart=True)

    def uninstall(self):
        """Run the uninstaller in its own window (it asks before deleting anything), then quit Wisp."""
        from tkinter import messagebox
        if not messagebox.askyesno(L(f"Uninstall {APP_NAME}", f"卸载 {APP_NAME}"),
                                   L(f"Close {APP_NAME} and open the uninstaller?\n\nIt asks whether to keep your "
                                     "settings and memory before deleting anything.",
                                     f"关闭 {APP_NAME} 并打开卸载程序？\n\n删除前会询问是否保留你的设置和记忆。"),
                                   parent=self.win):
            return
        import subprocess
        try:
            if sys.platform == "win32":
                subprocess.Popen(["cmd", "/c", "start", "Uninstall Wisp", str(ui.ROOT / "uninstall.bat")],
                                 cwd=str(ui.ROOT.parent))
            else:
                subprocess.Popen(["open", "-a", "Terminal", str(ui.ROOT / "Uninstall Wisp.command")])
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e), parent=self.win)
            return
        import os
        os._exit(0)   # quit now so the uninstaller can remove Wisp's files

    def remove_key(self):
        """Forget the saved key, so Claude Code's own sign-in is used instead."""
        credentials.save_api_key("")
        self.needs_restart = True
        for w in self.key_area.winfo_children():
            w.destroy()
        tk.Label(self.key_area, text=L("✓ Key removed. Wisp will use Claude Code's own sign-in after a restart.",
                                       "✓ 密钥已删除。重启后 Wisp 将使用 Claude Code 自己的登录。"),
                 bg=ui.BG, fg=ui.GREEN, font=self.f["small"], anchor="w").pack(fill="x", pady=4)

    def change_key(self):
        for w in self.key_area.winfo_children():
            w.destroy()
        row = tk.Frame(self.key_area, bg=ui.BG)
        row.pack(fill="x", pady=6)
        e = ui.entry(row, "", show="•", width=40, f=self.f["body"])
        e.pack(side="left", ipady=4)
        status = tk.Label(self.key_area, bg=ui.BG, fg=ui.DIM, font=self.f["small"], anchor="w")
        status.pack(fill="x")

        def check():
            status.config(text=L("Checking…", "正在验证……"), fg=ui.DIM)

            def work():
                ok, msg = credentials.check_api_key(e.get())
                if ok:
                    credentials.save_api_key(e.get())
                    self.needs_restart = True
                self.win.after(0, lambda: status.config(text=("✓ " + L("Saved. " + msg, "已保存。") if ok else "✗ " + msg),
                                                        fg=ui.GREEN if ok else ui.RED))
            threading.Thread(target=work, daemon=True).start()
        ui.FlatButton(row, L("Check & save", "验证并保存"), check, bg=self.accent, fg="#031018", hover=self.accent,
                      font=self.f["small"]).pack(side="left", padx=6)
        ui.FlatButton(row, L("Get a key", "获取密钥"), lambda: ui.open_url("https://console.anthropic.com/settings/keys"),
                      font=self.f["small"]).pack(side="left")

    def preview(self):
        import voice
        cfg = dict(ui.load_config(), **self.changes)
        zh = str(cfg.get("edge_voice", "")).startswith("zh-")
        # made on another thread: reading the Fish key from the Keychain can take a moment on a Mac
        threading.Thread(target=lambda: voice.Speaker(cfg).speak(
            "晚上好，这是我的声音。" if zh else "Good evening. This is how I sound."), daemon=True).start()

    # ---------- Live mode (Gemini Live) ----------
    def live_settings(self):
        r = self.row(L("Voice mode", "语音模式"),
                     L("Classic: Claude answers and Wisp reads it out. Live: a real-time call with Gemini Live - it "
                       "answers in about a second and you can cut in any time; Claude still does the work on your "
                       "computer in the background. Live needs a free Gemini API key.",
                       "经典：Claude 回答，Wisp 朗读。实时：和 Gemini Live 实时通话，大约一秒就回答，随时可以打断；"
                       "电脑上的事情仍由 Claude 在后台完成。实时模式需要免费的 Gemini API 密钥。"))
        self.dropdown(r, "voice_mode", [("classic", L("Classic", "经典")), ("live", L("Live (Gemini)", "实时（Gemini）"))],
                      "classic")
        r = self.row(L("Gemini API key", "Gemini API 密钥"),
                     L("Free from Google AI Studio. Stored encrypted on this computer.",
                       "可在 Google AI Studio 免费获取。加密保存在本机。"))
        btns = tk.Frame(r, bg=ui.CARD)
        btns.pack()
        self.button(btns, L("Set key", "设置密钥"), self.change_gemini_key).pack(side="left")
        self.button(btns, L("Remove", "删除"), self.remove_gemini_key, danger=True).pack(side="left", padx=(6, 0))
        self.gemini_area = tk.Frame(self.body, bg=ui.BG)
        self.gemini_area.pack(fill="x", padx=24)
        self.gemini_status = tk.Label(self.body, bg=ui.BG, fg=ui.DIM, font=self.f["small"], anchor="w",
                                      justify="left", wraplength=560)
        self.gemini_status.pack(fill="x", padx=28)
        import live
        r = self.row(L("Live voice", "实时语音"), L("Gemini's own voices.", "Gemini 自带的声音。"))
        self.dropdown(r, "live_voice", live.VOICES, "Charon")
        r = self.row(L("Hang up after quiet (seconds)", "安静多久后挂断（秒）"),
                     L("A Live call ends by itself when nobody's spoken for this long. Or say \"bye\", or press Stop.",
                       "多久没人说话后自动挂断。也可以说“再见”或按停止。"))
        self.slider(r, "live_idle_seconds", 25, 10, 90, 5)

    def _gemini_say(self, text, colour):
        self.win.after(0, lambda: self.gemini_status.winfo_exists() and self.gemini_status.config(text=text, fg=colour))

    def change_gemini_key(self):
        for w in self.gemini_area.winfo_children():
            w.destroy()
        row = tk.Frame(self.gemini_area, bg=ui.BG)
        row.pack(fill="x", pady=6)
        e = ui.entry(row, "", show="•", width=40, f=self.f["body"])
        e.pack(side="left", ipady=4)

        def save():
            key = e.get().strip()
            if len(key) < 20:
                self._gemini_say("✗ " + L("That doesn't look like a Gemini API key.", "这看起来不像 Gemini API 密钥。"), ui.RED)
                return
            self._gemini_say(L("Checking…", "正在验证……"), ui.DIM)

            def work():
                import credentials
                ok, msg = check_gemini_key(key)
                if ok:
                    try:
                        credentials.save_secret("gemini", key)
                    except OSError as exc:
                        ok, msg = False, str(exc)
                self._gemini_say(("✓ " + L("Saved. ", "已保存。") + msg) if ok else "✗ " + msg,
                                 ui.GREEN if ok else ui.RED)
            threading.Thread(target=work, daemon=True).start()
        ui.FlatButton(row, L("Check & save", "验证并保存"), save, bg=self.accent, fg="#031018", hover=self.accent,
                      font=self.f["small"]).pack(side="left", padx=6)
        ui.FlatButton(row, L("Get a free key", "免费获取密钥"), lambda: ui.open_url("https://aistudio.google.com/apikey"),
                      font=self.f["small"]).pack(side="left")

    def remove_gemini_key(self):
        def work():
            import credentials
            try:
                credentials.save_secret("gemini", "")
                self._gemini_say(L("Gemini key removed.", "已删除 Gemini 密钥。"), ui.DIM)
            except OSError as exc:
                self._gemini_say("✗ " + str(exc), ui.RED)
        threading.Thread(target=work, daemon=True).start()

    # ---------- Fish Audio (custom voices) ----------
    def fish_settings(self):
        r = self.row(L("Voice engine", "语音引擎"),
                     L("Microsoft: free, no setup. Fish Audio: any voice from their library, or your own "
                       "cloned voice - needs a Fish Audio API key (paid per use).",
                       "Microsoft：免费，无需设置。Fish Audio：可用其声音库中的任何声音或你克隆的声音，"
                       "需要 Fish Audio API 密钥（按用量付费）。"))
        self.dropdown(r, "voice_engine", [("edge", L("Microsoft (free)", "Microsoft（免费）")),
                                          ("fish", L("Fish Audio (custom)", "Fish Audio（自定义）"))],
                      "edge")

        import credentials
        has_key = bool(credentials.load_secret("fish")) if sys.platform != "darwin" else None
        r = self.row(L("Fish Audio API key", "Fish Audio API 密钥"),
                     L("Stored encrypted on this computer, like your Anthropic key.",
                       "和 Anthropic 密钥一样加密保存在本机。"))
        btns = tk.Frame(r, bg=ui.CARD)
        btns.pack()
        self.button(btns, L("Set key", "设置密钥") if not has_key else L("Change", "更改"),
                    self.change_fish_key).pack(side="left")
        self.button(btns, L("Remove", "删除"), self.remove_fish_key, danger=True).pack(side="left", padx=(6, 0))
        self.fish_key_area = tk.Frame(self.body, bg=ui.BG)
        self.fish_key_area.pack(fill="x", padx=24)

        r = self.row(L("Fish voice", "Fish 声音"),
                     L("Paste the voice's ID or its fish.audio link (open a voice on fish.audio and copy the "
                       "address).", "粘贴声音的 ID 或 fish.audio 链接（在 fish.audio 打开一个声音并复制地址）。"))
        e = holo.entry(r, self.cfg.get("fish_voice_id", ""), width=26, font=self.f["body"], accent=self.accent)
        e.pack(ipady=4)

        def voice_changed(_ev=None):
            import voice
            self._set("fish_voice_id", voice.fish_voice_id(e.get()))
        e.bind("<KeyRelease>", voice_changed)
        e.bind("<FocusOut>", voice_changed)

        r = self.row(L("Fish model", "Fish 模型"),
                     L("“Free” costs nothing but has no speed guarantee - good for trying it out.",
                       "“免费”版不收费，但不保证速度，适合试用。"))
        self.dropdown(r, "fish_model", [("s2.1-pro", "S2.1 Pro"), ("s2.1-pro-free", L("S2.1 Pro (free)", "S2.1 Pro（免费）")),
                                        ("s2-pro", "S2 Pro")], "s2.1-pro")
        r = self.row(L("Add Wisp's AI effect", "加上 Wisp 的 AI 效果"),
                     L("The subtle synthetic edge, on top of your custom voice.", "在自定义声音上加一点合成质感。"))
        self.switch(r, "fish_ai_effect", False)

        r = self.row(L("Test Fish voice", "测试 Fish 声音"),
                     L("Speaks a sample with the key and voice above, and tells you if anything's wrong.",
                       "用上面的密钥和声音播放示例，有问题会告诉你。"))
        self.button(r, L("▶  Test", "▶  测试"), self.test_fish).pack()
        self.fish_status = tk.Label(self.body, bg=ui.BG, fg=ui.DIM, font=self.f["small"], anchor="w",
                                    justify="left", wraplength=560)
        self.fish_status.pack(fill="x", padx=28)

    def _reload_voice(self):
        assistant = getattr(self.app, "assistant", None)
        if assistant is not None and hasattr(assistant, "reload_voice"):
            threading.Thread(target=assistant.reload_voice, daemon=True).start()

    def _fish_say(self, text, colour):
        self.win.after(0, lambda: self.fish_status.winfo_exists() and self.fish_status.config(text=text, fg=colour))

    def change_fish_key(self):
        for w in self.fish_key_area.winfo_children():
            w.destroy()
        row = tk.Frame(self.fish_key_area, bg=ui.BG)
        row.pack(fill="x", pady=6)
        e = ui.entry(row, "", show="•", width=40, f=self.f["body"])
        e.pack(side="left", ipady=4)

        def save():
            key = e.get().strip()
            if len(key) < 16:
                self._fish_say("✗ " + L("That doesn't look like a Fish Audio API key.", "这看起来不像 Fish Audio API 密钥。"), ui.RED)
                return
            self._fish_say(L("Checking…", "正在验证……"), ui.DIM)

            def work():
                import credentials
                ok, msg = check_fish_key(key)
                if ok:
                    try:
                        credentials.save_secret("fish", key)
                        self._reload_voice()
                    except OSError as exc:
                        ok, msg = False, str(exc)
                self._fish_say(("✓ " + L("Saved. ", "已保存。") + msg) if ok else "✗ " + msg,
                               ui.GREEN if ok else ui.RED)
            threading.Thread(target=work, daemon=True).start()
        ui.FlatButton(row, L("Check & save", "验证并保存"), save, bg=self.accent, fg="#031018", hover=self.accent,
                      font=self.f["small"]).pack(side="left", padx=6)
        ui.FlatButton(row, L("Get a key", "获取密钥"), lambda: ui.open_url("https://fish.audio/app/api-keys/"),
                      font=self.f["small"]).pack(side="left")

    def remove_fish_key(self):
        def work():
            import credentials
            try:
                credentials.save_secret("fish", "")
                self._reload_voice()
                self._fish_say(L("Fish Audio key removed. Wisp will use the Microsoft voice.",
                                 "已删除 Fish Audio 密钥。Wisp 将使用 Microsoft 声音。"), ui.DIM)
            except OSError as exc:
                self._fish_say("✗ " + str(exc), ui.RED)
        threading.Thread(target=work, daemon=True).start()

    def test_fish(self):
        cfg = dict(ui.load_config(), **self.changes)
        self._fish_say(L("Asking Fish Audio…", "正在请求 Fish Audio……"), ui.DIM)

        def work():
            import credentials
            import voice
            key = credentials.load_secret("fish")
            voice_id = (cfg.get("fish_voice_id") or "").strip()
            if not key:
                return self._fish_say("✗ " + L("Set your Fish Audio API key first.", "请先设置 Fish Audio API 密钥。"), ui.RED)
            if not voice_id:
                return self._fish_say("✗ " + L("Paste a voice ID or link first.", "请先粘贴声音 ID 或链接。"), ui.RED)
            zh = i18n.is_zh()
            try:
                data = voice.fish_tts("晚上好，这是我的新声音。" if zh else "Good evening. This is my new voice.",
                                      key, voice_id, cfg.get("fish_model", "s2.1-pro"))
            except voice.FishError as exc:
                return self._fish_say("✗ " + str(exc), ui.RED)
            import os
            import tempfile
            path = os.path.join(tempfile.gettempdir(), "wisp_fish_test.mp3")
            with open(path, "wb") as f:
                f.write(data)
            if cfg.get("fish_ai_effect"):
                path = voice.ai_voice(path)
            self._fish_say("✓ " + L("Working. Choose “Fish Audio” as the voice engine and save to use it.",
                                    "可以使用。把语音引擎选为“Fish Audio”并保存即可。"), ui.GREEN)
            import sysplat
            sysplat.AudioPlayer(path).play(lambda: False)
        threading.Thread(target=work, daemon=True).start()

    def check_updates(self):
        self.update_label.config(text=L("Checking…", "正在检查……"), fg=ui.DIM)

        def work():
            import app_info
            import updates
            if not app_info.repo_configured():
                msg, colour = L("Updates aren't set up in this copy (no GitHub repo in app_info.py).",
                                "此版本未配置更新（app_info.py 中没有 GitHub 仓库）。"), ui.DIM
            else:
                try:
                    info = updates.check()
                    if info:
                        msg, colour = L(f"Version {info['version']} is available! Use “Update now” in the menu.",
                                        f"新版本 {info['version']} 可用！请使用菜单中的“立即更新”。"), self.accent
                        self.app.events.put(("ui_update", info))
                    else:
                        msg, colour = L("You're on the latest version.", "已是最新版本。"), ui.GREEN
                except Exception as exc:
                    msg, colour = L(f"Couldn't check: {exc}", f"检查失败：{exc}"), ui.RED
            self.win.after(0, lambda: self.update_label.config(text=msg, fg=colour))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        if not self.changes:
            self.win.destroy()
            return
        if "share_usage_stats" in self.changes:
            telemetry.set_enabled(self.app.cfg, self.changes["share_usage_stats"])
        ui.save_config(self.changes)
        live = {k: v for k, v in self.changes.items()
                if k in ("user_name", "follow_up_listening", "auto_open_chat", "share_usage_stats", "talk_view",
                         "talking_interrupts", "widget_hide_seconds", "follow_up_check", "voice_mode", "live_voice", "live_idle_seconds",
                         "headphones_mode", "phone_screen", "long_task_ack")}
        self.app.cfg.update(live)  # these apply straight away
        voice = {k: v for k, v in self.changes.items() if k in VOICE_KEYS}
        if voice:   # a new voice applies straight away too: Wisp swaps its speaker
            self.app.cfg.update(voice)
            self._reload_voice()
        if self.needs_restart:
            self.status.config(text=L("Saved. Some changes need a restart.", "已保存。部分更改需要重启。"), fg=self.accent)
            self.save_btn.config(text=L("Restart now", "立即重启"))
            self.save_btn.command = self.app.restart
            self.changes = {}
        else:
            self.win.destroy()
