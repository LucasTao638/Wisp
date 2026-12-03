"""Codex as Wisp's brain (instead of Claude Code). Works with a ChatGPT account - every ChatGPT plan includes
Codex, the free one too - or an OpenAI API key.

Same job as brain.LiveSession: send a request, stream progress (tool steps, the SAY line), return the reply.
Codex reads its instructions from workspace/AGENTS.md, which is built from Wisp's CLAUDE.md (Codex doesn't
understand CLAUDE.md's @file imports, so they're pasted in). Each request runs `codex exec` and continues the
same conversation with `codex exec resume <thread>`.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import codex_setup

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT / "workspace"
AGENTS = WORKSPACE / "AGENTS.md"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

CODEX_NOTE = """
## You are running as Codex
You're Wisp's brain through OpenAI Codex. Everything above applies to you exactly as written: the SAY line
first, the speaking style, the widgets (show-chart, show-image, show-interactive, show-chat blocks), the
tools and the safety rules. "Claude" above means you. You can run shell commands directly; on Windows, app
control comes from the windows-mcp tools when they're available.
"""


def write_agents_md():
    """Build workspace/AGENTS.md from CLAUDE.md, with every @file import pasted in."""
    try:
        src = (WORKSPACE / "CLAUDE.md").read_text(encoding="utf-8")
    except OSError:
        return

    def expand(m):
        try:
            return (WORKSPACE / m.group(1)).read_text(encoding="utf-8")
        except OSError:
            return ""
    text = re.sub(r"^@([\w./-]+\.md)\s*$", expand, src, flags=re.M)
    text = "<!-- Built by Wisp from CLAUDE.md for Codex. Edit CLAUDE.md, not this file. -->\n" + text + CODEX_NOTE
    try:
        if not AGENTS.exists() or AGENTS.read_text(encoding="utf-8") != text:
            AGENTS.write_text(text, encoding="utf-8")
    except OSError:
        pass


def _mcp_overrides():
    """Windows app control (the same Windows-MCP server Claude uses), passed as config overrides."""
    if sys.platform != "win32":
        return []
    try:
        import brain
        cfg = json.loads(brain.MCP_CONFIG.read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError):
        return []
    out = []
    for name, server in cfg.items():
        key = re.sub(r"[^\w]", "_", name)
        out += ["-c", f"mcp_servers.{key}.command={json.dumps(server['command'])}",
                "-c", f"mcp_servers.{key}.args={json.dumps(server.get('args', []))}",
                "-c", f"mcp_servers.{key}.startup_timeout_sec=60"]
        for k, v in (server.get("env") or {}).items():
            out += ["-c", f"mcp_servers.{key}.env.{k}={json.dumps(v)}"]
    return out


def build_args(cfg, prompt, thread_id=None, last_message_file=None):
    codex = codex_setup.find_codex()
    if not codex:
        raise RuntimeError("Codex isn't installed. Open Settings > Brain and click 'Install it for me'.")
    args = [codex, "exec", "--json", "--skip-git-repo-check",
            # Wisp acts on your computer (opening apps, files, app control), so Codex needs to reach outside
            # its workspace; there's nobody to click "approve" in the background, so it runs without asking.
            # Wisp's own instructions still forbid dangerous actions.
            "--sandbox", "danger-full-access", "-c", 'approval_policy="never"',
            "-C", str(WORKSPACE)]
    model = cfg.get("codex_model")
    if model:
        args += ["-m", model]
    args += _mcp_overrides()
    for folder in cfg.get("extra_folders", []):
        folder = os.path.expanduser(folder)
        if os.path.isdir(folder):
            args += ["--add-dir", folder]
    if last_message_file:
        args += ["-o", str(last_message_file)]
    if thread_id:
        args += ["resume", thread_id]
    args.append(prompt)
    return args


def _env():
    import brain
    env = brain._env()
    env.pop("ANTHROPIC_API_KEY", None)
    import credentials
    key = credentials.load_secret("openai") if "openai" in credentials.SECRETS else None
    if key:
        env["CODEX_API_KEY"] = key
    return env


def _describe(item):
    """A short line for the activity list, like Claude's tool steps."""
    kind = item.get("type") or item.get("item_type") or ""
    if kind == "command_execution":
        return "Bash  " + str(item.get("command", ""))[:120]
    if kind == "mcp_tool_call":
        return f"mcp__{item.get('server', 'tool')}__{item.get('tool', '')}"
    if kind == "web_search":
        return "WebSearch  " + str(item.get("query", ""))[:100]
    if kind == "file_change":
        files = [c.get("path", "") for c in item.get("changes", []) if isinstance(c, dict)]
        return "Edit  " + ", ".join(Path(f).name for f in files)[:100]
    if kind in ("todo_list", "plan_update"):
        return "TodoWrite"
    return ""


class CodexSession:
    """Drop-in for brain.LiveSession, backed by `codex exec`."""

    def __init__(self, cfg, session_id=None):
        self.cfg = cfg
        self.session_id = session_id      # Codex's thread id
        self.proc = None
        self.lock = threading.Lock()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def warm_up(self):
        write_agents_md()                 # nothing to keep running: each request is its own process

    def ask(self, prompt, on_event=None, _retry=True):
        import brain
        on_event = on_event or (lambda kind, text: None)
        write_agents_md()
        out_file = Path(tempfile.gettempdir()) / f"wisp-codex-{os.getpid()}-{threading.get_ident()}.txt"
        try:
            out_file.unlink()
        except OSError:
            pass
        result = {"ok": False, "text": "", "session_id": self.session_id, "error": ""}
        try:
            args = build_args(self.cfg, prompt, self.session_id, out_file)
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace", cwd=str(WORKSPACE), env=_env(),
                                    creationflags=NO_WINDOW, **({} if sys.platform == "win32" else
                                                                {"start_new_session": True}))
        except (OSError, RuntimeError) as exc:
            result["error"] = str(exc)
            return result
        self.proc = proc
        stderr = []
        threading.Thread(target=lambda: stderr.extend(proc.stderr), daemon=True).start()
        say = brain._SayWatcher(on_event)
        last_text, failed = "", ""
        for line in proc.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = msg.get("type", "")
            if kind == "thread.started" and msg.get("thread_id"):
                result["session_id"] = self.session_id = msg["thread_id"]
            elif kind == "item.started":
                step = _describe(msg.get("item", {}))
                if step:
                    on_event("tool", step)
            elif kind == "item.completed":
                item = msg.get("item", {})
                if (item.get("type") or item.get("item_type")) in ("agent_message", "assistant_message"):
                    text = item.get("text") or ""
                    if text.strip():
                        last_text = text
                        on_event("text", text)
                        say.feed(text, final=True)
                        say.reset()
            elif kind == "turn.completed":
                result["ok"] = True
            elif kind in ("turn.failed", "error"):
                err = msg.get("error") or msg.get("message") or msg
                failed = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        proc.wait()
        self.proc = None
        try:
            final = out_file.read_text(encoding="utf-8").strip()
            out_file.unlink()
        except OSError:
            final = ""
        result["text"] = final or last_text
        if result["ok"] and result["text"]:
            return result
        err = failed or "".join(stderr).strip()[-500:] or f"Codex exited with code {proc.returncode}"
        if _retry and self.session_id and not result["text"] and re.search(r"session|thread|rollout|resume", err, re.I):
            self.session_id = None            # the saved conversation is gone: start a new one
            return self.ask(prompt, on_event, _retry=False)
        result["ok"] = False
        result["error"] = friendly_error(err)
        return result

    def stop(self):
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            import brain
            threading.Thread(target=brain.kill_tree, args=(proc,), daemon=True, name="wisp-kill").start()

    def reset(self):
        self.stop()
        self.session_id = None


def run_codex(prompt, cfg, session_id=None, on_event=None, background=False):
    """One-off request (background jobs)."""
    return CodexSession(cfg, session_id).ask(prompt, on_event)


def friendly_error(err):
    low = err.lower()
    if any(s in low for s in ("not logged in", "login", "unauthorized", "401", "auth")):
        return "Codex isn't signed in. Open Settings > Brain and click 'Sign in to Codex'."
    if any(s in low for s in ("usage limit", "rate limit", "quota", "429")):
        return "You've used up Codex's allowance for now (free ChatGPT accounts have a small limit). Try again later."
    return err
