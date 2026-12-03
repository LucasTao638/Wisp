"""Installing, signing in to and testing Codex (OpenAI's coding agent), for people who choose it as Wisp's brain.

Sign-in happens in Codex's own window ("Sign in with ChatGPT"), so Wisp never sees the password. Any ChatGPT
plan works, including the free one (with a smaller allowance).
"""
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"
NO_WINDOW = 0x08000000 if IS_WIN else 0
EXE = "codex.exe" if IS_WIN else "codex"
WIN_INSTALL = "irm https://chatgpt.com/codex/install.ps1 | iex"
MAC_INSTALL = "curl -fsSL https://chatgpt.com/codex/install.sh | sh"


def _candidates():
    home = Path.home()
    out = [home / ".local" / "bin" / EXE, home / ".codex" / "bin" / EXE]
    if IS_WIN:
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        roaming = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        out += [local / "Programs" / "codex" / EXE, local / "codex" / EXE, local / "Programs" / "Codex" / EXE,
                roaming / "npm" / "codex.cmd"]
    else:
        out += [Path("/opt/homebrew/bin/codex"), Path("/usr/local/bin/codex"), home / ".npm-global" / "bin" / "codex"]
    return out


def find_codex():
    path = shutil.which("codex")
    if path:
        return path
    for p in _candidates():
        if p.exists():
            return str(p)
    return None


def _run(args, timeout=90, env=None):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=timeout, creationflags=NO_WINDOW, env=env)


def version():
    path = find_codex()
    if not path:
        return None
    try:
        out = _run([path, "--version"], timeout=30).stdout.strip()
        return out.split()[-1] if out else "?"
    except Exception:
        return "?"


def install_codex(on_line=None):
    """Run OpenAI's official installer without a window. Returns (ok, message)."""
    env = dict(os.environ, CODEX_NON_INTERACTIVE="1")
    if IS_WIN:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", WIN_INSTALL]
    else:
        cmd = ["/bin/bash", "-c", MAC_INSTALL]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", env=env, creationflags=NO_WINDOW)
        lines = []
        for line in proc.stdout:
            line = line.strip()
            if line:
                lines.append(line)
                if on_line:
                    on_line(line)
        proc.wait(timeout=600)
    except Exception as e:
        return False, f"Couldn't run the Codex installer: {e}"
    if find_codex():
        return True, "Installed."
    return False, "The installer finished but Codex wasn't found. " + (lines[-1][:200] if lines else "")


def check_ready():
    """Send Codex one tiny request. Returns (state, message): 'ready', 'missing', 'signed_out',
    'limit' or 'error'."""
    path = find_codex()
    if not path:
        return "missing", "Codex isn't installed yet."
    try:
        r = _run([path, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
                  "Reply with just the word OK."], timeout=150)
    except subprocess.TimeoutExpired:
        return "error", "Codex didn't answer in time. Check your internet connection and try again."
    except Exception as e:
        return "error", f"Couldn't start Codex: {e}"
    out = (r.stdout + "\n" + r.stderr).strip()
    low = out.lower()
    if r.returncode == 0 and "ok" in low:
        return "ready", "Connected. Codex is ready."
    if any(s in low for s in ("not logged in", "codex login", "please log in", "sign in", "unauthorized", "401")):
        return "signed_out", "Codex isn't signed in yet."
    if any(s in low for s in ("usage limit", "rate limit", "quota", "429")):
        return "limit", "Codex is signed in, but the allowance is used up for now: " + out.splitlines()[-1][:160]
    last = out.splitlines()[-1][:200] if out else f"exit code {r.returncode}"
    return "error", "Codex replied with an error: " + last


def open_sign_in():
    """Open `codex login` in its own window, where OpenAI's sign-in runs. Returns (ok, message)."""
    path = find_codex()
    if not path:
        return False, "Install Codex first."
    try:
        if IS_WIN:
            safe = path.replace("'", "''")
            subprocess.Popen(["powershell", "-NoProfile", "-NoExit", "-Command",
                              f"$host.UI.RawUI.WindowTitle = 'Codex sign-in'; & '{safe}' login"],
                             creationflags=0x00000010)  # CREATE_NEW_CONSOLE
        elif IS_MAC:
            import tempfile
            quoted = "'" + path.replace("'", "'\\''") + "'"
            script = Path(tempfile.gettempdir()) / "Codex sign-in.command"
            script.write_text("#!/bin/bash\nclear\n" + quoted + " login\n", encoding="utf-8")
            script.chmod(0o755)
            subprocess.Popen(["open", "-a", "Terminal", str(script)])
        else:
            subprocess.Popen(["x-terminal-emulator", "-e", path, "login"])
        return True, ""
    except Exception as e:
        return False, f"Couldn't open Codex: {e}"


def status_card(parent, f, accent, on_ready=None):
    """A box showing whether Codex is installed and signed in, with Install / Sign in / Test buttons."""
    import tkinter as tk

    import holo
    import ui_kit as ui
    from i18n import L
    card = holo.Card(parent, accent=accent, padx=14, pady=10)
    top = tk.Frame(card, bg=ui.CARD)
    top.pack(fill="x")
    tk.Label(top, text="CODEX", bg=ui.CARD, fg=holo.MUTED, font=f["label"]).pack(side="left", padx=(0, 10))
    title = tk.Label(top, bg=ui.CARD, fg=ui.TEXT, font=f["body"], anchor="w")
    title.pack(side="left")
    buttons = tk.Frame(top, bg=ui.CARD)
    buttons.pack(side="right")
    status = tk.Label(card, bg=ui.CARD, fg=ui.DIM, font=f["small"], anchor="w", justify="left", wraplength=560)
    status.pack(fill="x", pady=(6, 0))
    busy = {"on": False}

    def safe(fn):
        try:
            card.after(0, fn)
        except Exception:
            pass

    def set_status(text, colour=None):
        safe(lambda: status.winfo_exists() and status.config(text=text, fg=colour or ui.DIM))

    def show_buttons(*specs):
        def draw():
            if not buttons.winfo_exists():
                return
            for w in buttons.winfo_children():
                w.destroy()
            for label, fn, primary in specs:
                holo.Button(buttons, label, fn, kind="primary" if primary else "ghost", font=f["small"],
                            accent=accent).pack(side="left", padx=(6, 0))
        safe(draw)

    def refresh():
        if find_codex():
            v = version()
            safe(lambda: title.winfo_exists() and title.config(text=L(f"✓ Codex installed ({v})",
                                                                         f"✓ 已安装 Codex（{v}）")))
            show_buttons((L("Sign in", "登录"), sign_in, False), (L("Test connection", "测试连接"), test, True))
        else:
            safe(lambda: title.winfo_exists() and title.config(text=L("Codex isn't installed", "尚未安装 Codex")))
            set_status(L("One click installs it with OpenAI's official installer (about a minute).",
                         "点一下即可用 OpenAI 官方安装程序安装（大约一分钟）。"))
            show_buttons((L("Install it for me", "帮我安装"), install, True))

    def install():
        if busy["on"]:
            return
        busy["on"] = True
        show_buttons()
        set_status(L("Installing Codex… (about a minute)", "正在安装 Codex……（大约一分钟）"))

        def work():
            ok, msg = install_codex(lambda line: set_status(L("Installing… ", "正在安装…… ") + line[:90]))
            busy["on"] = False
            set_status(L("✓ Installed. Now click Sign in.", "✓ 安装完成，请点击登录。") if ok else "✗ " + msg,
                       ui.GREEN if ok else ui.RED)
            threading.Thread(target=refresh, daemon=True).start()
        threading.Thread(target=work, daemon=True).start()

    def sign_in():
        ok, msg = open_sign_in()
        set_status(L("A window opened: choose “Sign in with ChatGPT” and finish in your browser (a free ChatGPT "
                     "account works). Then close that window and click Test connection.",
                     "已打开一个窗口：选择“Sign in with ChatGPT”，在浏览器中完成登录（免费 ChatGPT 账户也可以）。"
                     "然后关闭那个窗口，点击“测试连接”。") if ok else "✗ " + msg, None if ok else ui.RED)

    def test():
        if busy["on"]:
            return
        busy["on"] = True
        set_status(L("Testing… (a few seconds)", "正在测试……（几秒钟）"))

        def work():
            state, msg = check_ready()
            busy["on"] = False
            texts = {"ready": L("✓ Connected. Codex is ready.", "✓ 已连接，Codex 已就绪。"),
                     "signed_out": L("Not signed in yet. Click Sign in.", "还没有登录，请点击登录。"),
                     "missing": L("Codex isn't installed yet.", "尚未安装 Codex。")}
            set_status(texts.get(state, msg), ui.GREEN if state == "ready" else ui.RED)
            if state == "ready" and on_ready:
                safe(on_ready)
        threading.Thread(target=work, daemon=True).start()

    threading.Thread(target=refresh, daemon=True).start()
    return card
