"""Model access through the Claude Code command line in headless mode, so no API key is stored here."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time

MODEL = os.environ.get("COUNTER_MODEL", "claude-haiku-4-5")


def ask(system: str, prompt: str, use: dict, model: str = MODEL, retries: int = 3) -> str:
    cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--system-prompt", system, "--tools", "", "--strict-mcp-config", "--no-session-persistence"]
    for k in range(retries):
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=120, cwd="/tmp", env={**os.environ, "MAX_THINKING_TOKENS": "0"})
            j = json.loads(r.stdout)
            if not j.get("is_error"):
                use["calls"] = use.get("calls", 0) + 1
                return j["result"]
        except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError):
            pass
        time.sleep(4 * (k + 1))
    raise RuntimeError("model call failed")


def last_json(text: str) -> dict:
    """The last complete JSON object in a reply."""
    best, end = None, -1
    for m in re.finditer(r"\{", text):
        if m.start() < end:
            continue
        try:
            obj, n = json.JSONDecoder().raw_decode(text[m.start():])
        except json.JSONDecodeError:
            continue
        best, end = obj, m.start() + n
    if not isinstance(best, dict):
        raise ValueError("no JSON in the reply")
    return best
