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


SECTION_ICONS = {"Language": "文", "Claude": "◈", "You": "◉", "Voice": "◖", "Listening": "◍", "Look": "◐",
                 "System": "▣", "Feedback": "✎", "Updates": "⟳"}


def personalities():
    return [("butler", L("Composed butler - calm, polite, dry wit", "沉稳管家 - 冷静、礼貌、含蓄幽默")),
            ("friendly", L("Friendly - casual and relaxed", "亲切 - 随和、轻松"))]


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

        self.section("Claude")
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
        r = self.row(L("Model", "模型"), L("Which Claude model answers you.", "由哪个 Claude 模型回答你。"))
        self.dropdown(r, "model", models(), "sonnet", restart=True)

        self.section(L("You", "你"))
        r = self.row(L("Your name", "你的名字"), L("Used in greetings and the HUD.", "用于问候和全屏界面。"))
        self.text(r, "user_name")
        r = self.row(L("Personality", "性格"), L("How Wisp talks to you.", "Wisp 和你说话的方式。"))
        self.dropdown(r, "personality", personalities(), "butler", restart=True)

        self.section(L("Voice", "声音"))
        r = self.row(L("Voice engine", "语音引擎"),
                     L("Microsoft voices are free. Fish Audio lets you use your own or cloned voices with your "
                       "Fish Audio API key. If Fish Audio fails, Wisp falls back to the Microsoft voice.",
                       "微软声音免费。Fish Audio 可用你自己的 Fish Audio API 密钥使用自定义或克隆的声音。"
                       "Fish Audio 出错时 Wisp 会改用微软声音。"))
        self.dropdown(r, "voice_engine", [("edge", L("Microsoft (free)", "微软（免费）")),
                                          ("fish", L("Fish Audio (custom voices)", "Fish Audio（自定义声音）"))],
                      "edge", restart=True)
        r = self.row(L("Fish Audio API key", "Fish Audio API 密钥"),
                     L(f"Currently: {credentials.fish_masked()}. Stored encrypted on this computer.",
                       f"当前：{credentials.fish_masked()}。加密保存在本机。"))
        btns = tk.Frame(r, bg=ui.CARD)
        btns.pack()
        self.button(btns, L("Change", "更改"), self.change_fish_key).pack(side="left")
        self.button(btns, L("Get a key", "获取密钥"),
                    lambda: __import__("webbrowser").open("https://fish.audio/app/api-keys/")).pack(side="left", padx=(6, 0))
        if credentials.load_fish_key():
            self.button(btns, L("Remove", "删除"), self.remove_fish_key, danger=True).pack(side="left", padx=(6, 0))
        self.fish_area = tk.Frame(self.body, bg=ui.BG)
        self.fish_area.pack(fill="x", padx=24)
        r = self.row(L("Fish Audio voice ID", "Fish Audio 声音 ID"),
                     L("Paste a voice's ID or its fish.audio link. Works with any voice in the library or one you cloned.",
                       "粘贴声音的 ID 或 fish.audio 链接。可使用声音库中的任意声音或你克隆的声音。"))
        self.text(r, "fish_voice_id", "", width=26, restart=True)
        r = self.row(L("Fish Audio model", "Fish Audio 模型"),
                     L("s2-pro is the paid model; s2.1-pro-free is the free one for trying it out.",
                       "s2-pro 为付费模型；s2.1-pro-free 为免费试用模型。"))
        self.dropdown(r, "fish_model", [("s2-pro", "s2-pro"), ("s2.1-pro-free", "s2.1-pro-free")],
                      "s2-pro", restart=True)
        r = self.row(L("Add the Composed AI effect to Fish voices", "给 Fish 声音加上沉稳 AI 效果"),
                     L("Off keeps your voice exactly as it is. Your speaking speed setting applies either way.",
                       "关闭则保持声音原样。语速设置在两种情况下都有效。"))
        self.switch(r, "fish_ai_effect", False, restart=True)
        r = self.row(L("Test Fish Audio", "测试 Fish Audio"),
                     L("Checks the key, voice ID and model, and tells you in plain words what's wrong.",
                       "检查密钥、声音 ID 和模型，并用简单的话告诉你哪里有问题。"))
        self.button(r, L("Test", "测试"), self.test_fish).pack()
        self.fish_status = tk.Label(self.body, text="", bg=ui.BG, fg=ui.DIM, font=self.f["small"], anchor="w",
                                    wraplength=540, justify="left")
        self.fish_status.pack(fill="x", padx=24)

        r = self.row(L("Voice", "声音"))
        voices = ui.VOICES_ZH + ui.VOICES if i18n.is_zh() else ui.VOICES + ui.VOICES_ZH
        self.voice_var = self.dropdown(r, "edge_voice", voices, voices[0][0], restart=True)
        r = self.row(L("Voice style", "声音风格"),
                     L("Composed AI: a little deeper and slower, with a subtle synthetic edge.",
                       "沉稳 AI：稍低沉、稍慢，带一点合成质感。"))
        self.dropdown(r, "voice_style", [("ai", L("Composed AI", "沉稳 AI")), ("natural", L("Natural", "自然"))],
                      "ai", restart=True)
        r = self.row(L("Hear it", "试听"), L("Plays a sample with the voice and speed above.", "用上面的声音和语速播放一段示例。"))
        self.button(r, L("▶  Preview", "▶  试听"), self.preview).pack()
        r = self.row(L("Speaking speed", "语速"))
        self.slider(r, "edge_rate", "+8%", -30, 40, 2, restart=True, fmt="percent")
        r = self.row(L("Speak replies out loud", "朗读回复"), L("Off = replies are shown but not spoken.", "关闭后只显示回复，不朗读。"))
        self.switch(r, "speak_replies", True, restart=True)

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
                     L("Reopens the mic when Wisp asks you something.", "Wisp 向你提问时自动重新打开麦克风。"))
        self.switch(r, "follow_up_listening", True)
        r = self.row(L("Push-to-talk key", "按住说话键"), L("e.g. f9, alt_r (Right Alt / Option), ctrl+alt+t",
                                                         "例如 f9、alt_r（右 Alt / Option）、ctrl+alt+t"))
        self.text(r, "talk_key", "f9", width=10, restart=True)

        r = self.row(L("Conversation mode", "对话模式"),
                     L("After each reply, keep listening so you can just carry on - no wake phrase. "
                       "Say “that's all” or stay quiet to finish.",
                       "每次回答后继续听，你可以直接接着说，不用唤醒词。说“没事了”或不说话即结束。"))
        self.switch(r, "conversation_mode", True)
        r = self.row(L("Keep listening for", "继续听多久"), L("Seconds after each reply.", "每次回答后的秒数。"))
        self.slider(r, "conversation_seconds", 8, 4, 20, 1)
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
        r = self.row(L("When you talk to Wisp", "和 Wisp 对话时"),
                     L("Side widget doesn't dim the screen.", "侧边小窗不会让屏幕变暗。"))
        self.dropdown(r, "talk_view", [("widget", L("Show the side widget", "显示侧边小窗")),
                                       ("hud", L("Show the full-screen HUD", "显示全屏界面")),
                                       ("orb", L("Just the orb", "只显示光球"))], "widget")
        r = self.row(L("HUD background darkness", "全屏界面背景暗度"))
        self.slider(r, "hud_dim", 0.55, 0.0, 0.9, 0.05)
        r = self.row(L("Show / hide shortcut", "显示 / 隐藏快捷键"))
        self.text(r, "show_hide_key", "ctrl+shift+space", width=18, restart=True)
        r = self.row(L("Full HUD shortcut", "全屏界面快捷键"))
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

    def _fish_cfg(self):
        return dict(ui.load_config(), **self.changes, voice_engine="fish")

    def test_fish(self):
        """Try the key / voice ID / model as typed (even before saving) and say what's wrong, if anything."""
        import voice
        self.fish_status.config(text=L("Testing…", "正在测试……"), fg=ui.DIM)

        def work():
            sp = voice.Speaker(self._fish_cfg())
            if self.fish_key_pending:
                sp._fish_key = self.fish_key_pending
            ok, msg = sp.check_fish()
            if ok:
                sp.speak("Good evening. This is how I sound.")
            self.win.after(0, lambda: self.fish_status.config(
                text=("✓ " if ok else "✗ ") + msg, fg=ui.GREEN if ok else ui.RED))
        threading.Thread(target=work, daemon=True).start()

    fish_key_pending = None

    def remove_fish_key(self):
        credentials.save_fish_key("")
        self.fish_key_pending = None
        self.needs_restart = True
        self.fish_status.config(text=L("✓ Fish Audio key removed.", "✓ Fish Audio 密钥已删除。"), fg=ui.GREEN)

    def change_fish_key(self):
        for w in self.fish_area.winfo_children():
            w.destroy()
        row = tk.Frame(self.fish_area, bg=ui.BG)
        row.pack(fill="x", pady=6)
        e = ui.entry(row, "", show="•", width=40, f=self.f["body"])
        e.pack(side="left", ipady=4)

        def save():
            key = e.get().strip()
            if len(key) < 16:
                self.fish_status.config(text=L("✗ That doesn't look like a Fish Audio API key.",
                                               "✗ 这看起来不像 Fish Audio API 密钥。"), fg=ui.RED)
                return
            credentials.save_fish_key(key)
            self.fish_key_pending = key
            self.needs_restart = True
            for w in self.fish_area.winfo_children():
                w.destroy()
            self.fish_status.config(text=L("✓ Key saved. Press Test to check it.", "✓ 密钥已保存。点击测试进行检查。"),
                                    fg=ui.GREEN)
        ui.FlatButton(row, L("Save key", "保存密钥"), save, bg=self.accent, fg="#031018", hover=self.accent,
                      font=self.f["small"]).pack(side="left", padx=6)

    def preview(self):
        import voice
        cfg = dict(ui.load_config(), **self.changes)
        zh = str(cfg.get("edge_voice", "")).startswith("zh-")
        voice.Speaker(cfg).speak("晚上好，这是我的声音。" if zh else "Good evening. This is how I sound.")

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
                if k in ("user_name", "follow_up_listening", "full_hud", "hud_dim", "share_usage_stats", "talk_view",
                         "talking_interrupts", "widget_hide_seconds", "conversation_mode", "conversation_seconds",
                         "headphones_mode", "phone_screen", "long_task_ack")}
        self.app.cfg.update(live)  # these apply straight away
        if self.needs_restart:
            self.status.config(text=L("Saved. Some changes need a restart.", "已保存。部分更改需要重启。"), fg=self.accent)
            self.save_btn.config(text=L("Restart now", "立即重启"))
            self.save_btn.command = self.app.restart
            self.changes = {}
        else:
            self.win.destroy()
