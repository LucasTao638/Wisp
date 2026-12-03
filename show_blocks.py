"""Finds the show-blocks Claude puts in a reply (charts, pictures, interactives, "open the chat") and takes
them out. No window code here, so the assistant core can use it anywhere."""
import json
import re
import time

import i18n

L = lambda en, zh: zh if i18n.is_zh() else en
BLOCK = re.compile(r"```[ \t]*show-(chart|image|interactive|chat)[ \t]*\n?(.*?)(?:\n)?```[ \t]*", re.S | re.I)


def extract(body):
    """Pull show-blocks out of a reply. Returns (reply without them, [payloads])."""
    shows = []
    counter = int(time.time() * 1000) % 10_000_000

    def take(m):
        nonlocal counter
        kind, content = m.group(1).lower(), m.group(2).strip()
        counter += 1
        sid = f"{kind}-{counter}"
        if kind == "chart":
            try:
                spec = json.loads(content)
            except json.JSONDecodeError as exc:
                print(f"(chart data wasn't valid JSON: {exc})")
                return ""
            shows.append({"kind": "chart", "id": sid, "title": str(spec.get("title") or L("Chart", "图表")),
                          "spec": spec})
        elif kind == "image":
            lines = [x.strip() for x in content.splitlines() if x.strip()]
            if lines:
                shows.append({"kind": "image", "id": sid, "src": lines[0],
                              "title": lines[1] if len(lines) > 1 else L("Picture", "图片")})
        elif kind == "interactive":
            title = re.search(r"<title>(.*?)</title>", content, re.S | re.I) or \
                re.search(r"<h1[^>]*>(.*?)</h1>", content, re.S | re.I)
            title = re.sub(r"<[^>]+>", "", title.group(1)).strip() if title else L("Interactive", "互动讲解")
            shows.append({"kind": "interactive", "id": sid, "title": title[:60], "html": content})
        elif kind == "chat":
            shows.append({"kind": "chat", "id": sid})
        return ""

    clean = BLOCK.sub(take, body or "")
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, shows


def wants_chat(body):
    """Written details worth having on screen: links, code, or a long answer."""
    return bool(re.search(r"https?://|```", body or "")) or len(body or "") > 600
