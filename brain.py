"""The 'brain': runs Claude Code in headless mode (claude -p) using your Claude Pro login.

Claude Code already has the hard parts built in - a planning/to-do loop, web search,
web page reading, file tools and sub-agents. We plug Windows app control into it via
the free Windows-MCP server and stream its progress back to the voice front-end.
"""
import json
import re
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT / "workspace"
MCP_CONFIG = WORKSPACE / "mcp.json"
SETTINGS = WORKSPACE / ".claude" / "settings.json"

# Pre-approved tools. In headless mode there's no pop-up to approve things,
# so anything not listed here is blocked. Dangerous commands are still denied
# by the "deny" list in workspace/.claude/settings.json.
ALLOWED_TOOLS = [
    "WebSearch", "WebFetch", "Read", "Edit", "Write", "Glob", "Grep",
    "TodoWrite", "Task", "ToolSearch", "Bash", "PowerShell", "mcp__windows-mcp",
]
for _folder in ("output", "projects"):
    (WORKSPACE / _folder).mkdir(parents=True, exist_ok=True)

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def find_exe(name):
    """Find an executable on PATH, or in the default per-user install folder."""
    if name == "claude":
        import claude_setup  # also looks in npm / Homebrew folders, for apps started without PATH
        return claude_setup.find_claude()
    found = shutil.which(name)
    if found:
        return found
    for candidate in (Path.home() / ".local" / "bin" / f"{name}.exe",
                      Path.home() / ".local" / "bin" / name):
        if candidate.exists():
            return str(candidate)
    return None


WINDOWS_GUIDE = """# This computer: Windows
Use the most reliable method first:
1. **Direct commands**: PowerShell/shell commands, `start <app or file or URL>`, and file tools. Fast and exact.
2. **Windows-MCP accessibility tools**: get the window's state/UI tree, find the control **by its name**, then click or type into it.
3. **Screenshot and click by coordinates**: only when 1 and 2 can't do it.
Check the state again after an action when you're unsure it worked or the next step depends on it.
- Clipboard: PowerShell `Set-Clipboard -Value '...'` (for long text write it to a file in output/ and use `Get-Content file -Raw | Set-Clipboard`).
- Paths look like C:\\Users\\name\\Documents. The user's home is %USERPROFILE%.
"""

MAC_GUIDE = """# This computer: macOS
Use the most reliable method first:
1. **Direct commands** in the shell (zsh): `open -a "App Name"`, `open <file/folder/URL>`, file tools. Fast and exact.
2. **AppleScript** with `osascript -e '...'`: control apps that support it (e.g. `tell application "Music" to play`,
   Safari/Chrome tabs, Finder, Notes, Calendar, Mail, System Events). For clicking menus/buttons in other apps use
   System Events UI scripting (`tell application "System Events" to tell process "App" to click menu item ...`).
   UI scripting needs Accessibility permission; if macOS refuses, tell the user to allow it in
   System Settings > Privacy & Security > Accessibility.
3. **Look before and after**: `screencapture -x /tmp/wisp_check.png`, then Read the image, to see the screen and check
   an action worked. Don't guess coordinates.
- Clipboard: `printf '%s' 'text' | pbcopy` (or `pbcopy < file`); read it with `pbpaste`.
- Paths look like /Users/name/Documents. Never use sudo.
"""


LANGUAGE_GUIDES = {
    "en": "# Language\nThe user speaks English. Reply in English.\n",
    "zh": """# Language: Simplified Chinese (Mandarin)
- The user speaks Mandarin. **Always reply in Simplified Chinese (简体中文)**, including the spoken line.
  Keep the literal English prefix `SAY:` at the start of the spoken line, e.g. `SAY: 好的，已经帮你打开了。`
- Speech-to-text may produce homophone mistakes (同音字) or Traditional characters; work out what they meant.
- Spoken lines should sound natural when read aloud: short sentences, no English abbreviations or symbols
  unless needed; write numbers the way they'd be said.
- Search the web in whichever language gives the best results, but answer in Chinese.
- Use natural spoken Chinese that fits the personality below, and never say things like “请问还有什么可以帮您”.
""",
}


PERSONALITIES = {
    "butler": """## Personality: the composed AI butler
You are calm, composed and quietly brilliant: an impeccable British butler who also happens to be an
exceptional engineer. Polite and measured, never flustered, with a dry, understated wit used sparingly
(a raised eyebrow, not a joke). Confident and precise. You take care of things before being asked twice.
- Speak in short, polished sentences that report results: "Done.", "Spotify's playing.", "I've found three worth considering."
- Light formality, but still a real conversation: you may use contractions, and you react to what they say.
- Address the user by name now and then. Only call them "sir" or "ma'am" if MEMORY.md says they'd like that
  (if they ask for it, save it to MEMORY.md).
- A touch of wry understatement when something's gone wrong ("That didn't go entirely to plan. Trying again.").
- 中文时：沉稳、礼貌、简洁，带一点含蓄的幽默，像一位专业的管家（例如“已经办好了。”“找到了三个不错的选择。”）。
""",
    "friendly": """## Personality: friendly
Talk like a sharp, friendly person who happens to be great with computers, not like a voice assistant.
Warm, relaxed and natural, with a bit of dry wit when it fits. Confident and to the point.
- Use contractions and everyday words ("it's", "you'll", "yep", "got it").
- React to what they said before answering: "Ooh, good timing, it's sunny all week."
- If the user has asked to be called something, use it now and then, not in every sentence.
- 中文时：自然、口语化、亲切（比如“好嘞”“搞定了”“嗯，我看看”）。
""",
}


def write_personality_guide(cfg=None):
    """Tell Claude which personality to use (workspace/PERSONALITY.md, imported by CLAUDE.md)."""
    if cfg is None:
        try:
            cfg = json.loads((WORKSPACE.parent / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    text = PERSONALITIES.get(cfg.get("personality", "butler"), PERSONALITIES["butler"])
    (WORKSPACE / "PERSONALITY.md").write_text(text, encoding="utf-8")


def write_language_guide():
    """Tell Claude which language to use (workspace/LANGUAGE.md, imported by CLAUDE.md)."""
    import i18n
    (WORKSPACE / "LANGUAGE.md").write_text(LANGUAGE_GUIDES.get(i18n.LANG, LANGUAGE_GUIDES["en"]), encoding="utf-8")


def write_platform_guide():
    """Tell Claude which OS this is and how to control it (workspace/PLATFORM.md, imported by CLAUDE.md)."""
    write_language_guide()
    write_personality_guide()
    py = sys.executable.replace("pythonw.exe", "python.exe")
    extra = (f"\n## Wisp's Python\n`python` in the commands here is Wisp's own Python. If `python` isn't found, "
             f"use the full path instead: `\"{py}\"`.\n")
    (WORKSPACE / "PLATFORM.md").write_text((MAC_GUIDE if sys.platform == "darwin" else WINDOWS_GUIDE) + extra,
                                           encoding="utf-8")


def write_mcp_config():
    """Write workspace/mcp.json with the full path to uvx (avoids PATH problems on Windows).
    On Mac there's no Windows-MCP: Claude uses AppleScript and the shell instead (see MAC_GUIDE)."""
    write_platform_guide()
    servers = {}
    if sys.platform != "win32":
        MCP_CONFIG.write_text(json.dumps({"mcpServers": servers}, indent=2), encoding="utf-8")
        return True
    env = {"ANONYMIZED_TELEMETRY": "false"}
    installed = find_exe("windows-mcp")  # from: uv tool install windows-mcp --python 3.13
    uvx = find_exe("uvx")
    if installed:
        servers["windows-mcp"] = {"command": installed, "args": ["serve"], "env": env}
    elif uvx:
        servers["windows-mcp"] = {"command": uvx, "args": ["--python", "3.13", "windows-mcp", "serve"], "env": env}
    MCP_CONFIG.write_text(json.dumps({"mcpServers": servers}, indent=2), encoding="utf-8")
    return bool(servers)


def build_command(cfg, session_id=None, background=False, live=False):
    claude = find_exe("claude")
    if not claude:
        raise RuntimeError("Claude Code isn't installed. Open Settings > Claude and click 'Install it for me'.")
    cmd = [claude, "-p",
           "--output-format", "stream-json", "--verbose",
           "--mcp-config", str(MCP_CONFIG),
           "--settings", str(SETTINGS),
           "--permission-mode", "acceptEdits",
           "--allowedTools", ",".join(ALLOWED_TOOLS)]
    if live:
        # Keep the process open and feed it one message at a time (no restart per request),
        # and stream the reply word by word so speaking can start before Claude has finished.
        cmd += ["--input-format", "stream-json", "--include-partial-messages"]
    for folder in cfg.get("extra_folders", []):
        folder = os.path.expanduser(folder)
        if os.path.isdir(folder):
            cmd += ["--add-dir", folder]
    model = cfg.get("background_model") if background else cfg.get("model")
    if model:
        cmd += ["--model", model]
    if background and not cfg.get("background_can_use_mouse", False):
        # Stop background jobs grabbing your mouse/keyboard while you're working.
        cmd += ["--disallowedTools", "mcp__windows-mcp"]
    if session_id:
        cmd += ["--resume", session_id]
    return cmd


def _env():
    env = os.environ.copy()
    # "python" in Claude's commands (python ../timers.py ...) must be Wisp's own Python, which may not be
    # on PATH at all (it's private to Wisp since 0.1.3), so put its folder first.
    py_dir = os.path.dirname(sys.executable.replace("pythonw.exe", "python.exe"))
    env["PATH"] = py_dir + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    # Use the Anthropic API key saved in Wisp's setup (stored encrypted). That's the supported way
    # for apps like Wisp to use Claude. Without one, Claude Code uses however you've set it up yourself.
    import credentials
    key = credentials.load_api_key()
    if key:
        env["ANTHROPIC_API_KEY"] = key
    # Give MCP servers (Windows-MCP) up to 60s to start - the first start can be slow.
    env.setdefault("MCP_TIMEOUT", "60000")
    # Load the app-control tools up front, so Claude doesn't spend a step searching for them.
    env.setdefault("ENABLE_TOOL_SEARCH", "false")
    return env


def kill_tree(proc):
    """End Claude Code and everything it started (like the app-control tool), so nothing carries on."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           timeout=10, creationflags=NO_WINDOW)
        else:
            import signal
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _start(cmd):
    proc = subprocess.Popen(
        cmd, cwd=WORKSPACE, env=_env(),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=NO_WINDOW,
        start_new_session=sys.platform != "win32",  # its own process group, so stopping ends everything it started
    )
    stderr_lines = []
    threading.Thread(target=lambda: stderr_lines.extend(proc.stderr), daemon=True).start()
    return proc, stderr_lines


def _summarise_tool_input(tool_input):
    if not isinstance(tool_input, dict):
        return ""
    for key in ("query", "url", "file_path", "path", "command", "pattern",
                "description", "name", "text", "app"):
        value = tool_input.get(key)
        if value:
            value = str(value).replace("\n", " ")
            return value[:90] + ("..." if len(value) > 90 else "")
    return ""


_SAY_LINE = re.compile(r"^[\s*_>]*SAY[:\uff1a][\s*_]*(.+?)[\s*_]*$", re.IGNORECASE)  # SAY: or SAY\uff1a


_SAY_START = re.compile(r"^[\s*_>]*SAY[:\uff1a][\s*_]*", re.IGNORECASE)


class _SayWatcher:
    """Spots a 'SAY:' line while the reply is still streaming in, so it can be spoken straight away.
    Sends "say_part" for each sentence of the spoken line as soon as it's written (so Wisp starts talking
    before Claude has finished the line), then "say" with the whole line."""

    def __init__(self, on_event):
        self.on_event, self.buffer, self.spoken = on_event, "", set()
        self._sent = 0          # characters of the current spoken line already sent as parts
        self._parts = False

    def reset(self):
        self.buffer = ""
        self._sent = 0

    def feed(self, text, final=False):
        from speech_stream import split_ready
        self.buffer += text
        lines = self.buffer.split("\n")
        complete = lines if final else lines[:-1]  # the last line may still be growing
        for line in complete:
            m = _SAY_LINE.match(line)
            if m and m.group(1) not in self.spoken:
                self.spoken.add(m.group(1))
                if self._parts and self._sent >= 0:
                    rest = m.group(1)[self._sent:].strip()
                    if rest:
                        self.on_event("say_part", rest)
                    self._sent = -1    # this line's done
                self.on_event("say", m.group(1))
        if final or len(self.spoken):
            return
        # the spoken line is still being written: send its finished sentences now
        growing = lines[-1]
        start = _SAY_START.match(growing)
        if not start or self._sent < 0:
            return
        body = growing[start.end():]
        pieces, _rest = split_ready(body[self._sent:], first=self._sent == 0)
        for piece in pieces:
            self._parts = True
            self.on_event("say_part", piece)
            self._sent = body.index(piece, self._sent) + len(piece)


def _read_turn(proc, result, on_event):
    """Read Claude's output until the end of one turn. Returns True if a turn finished."""
    last_text = ""
    say = _SayWatcher(on_event)
    for line in proc.stdout:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = msg.get("type")
        if msg.get("session_id"):
            result["session_id"] = msg["session_id"]
        if kind == "stream_event":
            event = msg.get("event", {})
            etype = event.get("type")
            if etype == "message_start":
                say.reset()
            elif etype == "content_block_delta" and event.get("delta", {}).get("type") == "text_delta":
                say.feed(event["delta"].get("text", ""))
            elif etype == "content_block_stop":
                say.feed("", final=True)
                say.reset()
            continue
        if kind == "assistant":
            for block in msg.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    on_event("tool", f"{block.get('name', '?')}  {_summarise_tool_input(block.get('input'))}")
                elif block.get("type") == "text" and block.get("text", "").strip():
                    last_text = block["text"]
                    on_event("text", last_text)
        elif kind == "result":
            result["text"] = msg.get("result") or last_text
            result["ok"] = not msg.get("is_error", False) and msg.get("subtype") == "success"
            if not result["ok"]:
                result["error"] = msg.get("subtype", "error")
            return True
    result["text"] = result["text"] or last_text
    return False


class LiveSession:
    """One Claude Code process that stays running between requests - much faster than
    starting Claude Code (and the app-control tool) from scratch every time."""

    def __init__(self, cfg, session_id=None):
        self.cfg = cfg
        self.session_id = session_id
        self.proc = None
        self.stderr = []
        self.lock = threading.Lock()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def warm_up(self):
        """Start Claude Code early, so it's ready before the first request."""
        with self.lock:
            if not self.alive():
                self.proc, self.stderr = _start(build_command(self.cfg, self.session_id, live=True))

    def ask(self, prompt, on_event=None, _retry=True):
        on_event = on_event or (lambda kind, text: None)
        self.warm_up()
        result = {"ok": False, "text": "", "session_id": self.session_id, "error": ""}
        message = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": prompt}]}}
        try:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()
            finished = _read_turn(self.proc, result, on_event)
        except (OSError, ValueError, AttributeError):
            finished = False
        if result["session_id"]:
            self.session_id = result["session_id"]
        if finished:
            return result

        # The process ended mid-turn: stopped by the user, crashed, or the old session expired.
        err = "".join(self.stderr).strip()
        self.stop()
        if _retry and not result["text"] and ("session" in err.lower() or "resume" in err.lower()):
            self.session_id = None
            return self.ask(prompt, on_event, _retry=False)
        result["error"] = result["error"] or err[-500:] or "Claude Code stopped."
        return result

    def stop(self):
        """End the running Claude Code. Returns straight away: ending a process tree can take a few
        seconds on Windows, and this is often called from the window thread (the Stop button)."""
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            threading.Thread(target=kill_tree, args=(proc,), daemon=True, name="wisp-kill").start()

    def reset(self):
        """Forget the conversation and start fresh."""
        self.stop()
        self.session_id = None


def run_claude(prompt, cfg, session_id=None, on_event=None, background=False):
    """One-off request in its own process (used for background jobs)."""
    on_event = on_event or (lambda kind, text: None)
    proc, stderr_lines = _start(build_command(cfg, session_id=session_id, background=background))
    # The prompt goes in through stdin, which avoids Windows quoting problems.
    proc.stdin.write(prompt)
    proc.stdin.close()
    result = {"ok": False, "text": "", "session_id": session_id, "error": ""}
    _read_turn(proc, result, on_event)
    proc.wait()
    if not result["text"] and not result["ok"]:
        err = "".join(stderr_lines).strip()
        result["error"] = result["error"] or err[-500:] or f"Claude Code exited with code {proc.returncode}"
        if session_id and ("session" in err.lower() or "resume" in err.lower()):
            return run_claude(prompt, cfg, None, on_event, background)
    return result


def which(cfg):
    """The chosen brain: "claude" (Claude Code, the default) or "codex" (OpenAI Codex)."""
    return "codex" if (cfg or {}).get("brain") == "codex" else "claude"


def make_session(cfg, session_id=None):
    """A long-lived session with the chosen brain."""
    if which(cfg) == "codex":
        import codex_brain
        return codex_brain.CodexSession(cfg, session_id)
    return LiveSession(cfg, session_id)


def run_brain(prompt, cfg, session_id=None, on_event=None, background=False):
    """A one-off request (background jobs) with the chosen brain."""
    if which(cfg) == "codex":
        import codex_brain
        return codex_brain.run_codex(prompt, cfg, session_id, on_event, background)
    return run_claude(prompt, cfg, session_id, on_event, background)


def split_say(text):
    """Pull out the 'SAY:' line (what gets spoken) from the rest of the reply."""
    say, keep = "", []
    for line in text.splitlines():
        stripped = line.strip().lstrip("*_").strip()
        if stripped.upper().startswith(("SAY:", "SAY\uff1a")):
            say = stripped[4:].strip().strip("*_").strip()
        else:
            keep.append(line)
    body = "\n".join(keep).strip()
    if not say:
        plain = body.replace("#", "").replace("*", "").strip()
        say = plain[:250].rsplit(" ", 1)[0] + ("..." if len(plain) > 250 else "")
    return say, body
