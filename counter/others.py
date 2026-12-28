"""Two common ways to build the same assistant, used for comparison. Both get the same catalog and the same model."""
from __future__ import annotations

import json
import math
import re
from collections import Counter

from .catalog import MODELS, TYPES
from .fitment import current
from .llm import ask, last_json

RULES = """You are the parts counter of a car parts seller. Repair shops ask you which part fits a car, or whether a part number fits.
Rules: Only name parts that surely fit this exact car. List every brand that fits. If a missing detail changes which part fits, ask one short question for it.
Do not ask for details that do not change the answer. If the car or the part is not in the catalog, say so. A replaced number means: use the new one."""
FINAL = """Answer with one JSON object:
{"say": "<your message to the shop>", "parts": [<part numbers that fit, for a request to find a part>], "ask": <true if you ask a question>, "fits": <true or false if the shop asked whether a number fits, else null>}"""


def words(t):
    return re.findall(r"[a-z0-9.]+", t.lower())


class Search:
    """BM25 over one text line per fitment row, car series and replaced number."""

    def __init__(self, cat):
        self.docs = [json.dumps(dict(cat["parts"][f["part"]], **f)) for f in cat["fits"]]
        self.docs += ["car series: " + json.dumps(g) for g in cat["cars"]] + [f"part number {a} was replaced by {b}" for a, b in cat["replaced_by"].items()]
        self.tf = [Counter(words(d) + ([str(y) for y in range(f["first"], f["last"] + 1)] if (f := (cat["fits"][i] if i < len(cat["fits"]) else None)) else [])) for i, d in enumerate(self.docs)]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / len(self.len)
        df = Counter(w for t in self.tf for w in t)
        self.idf = {w: math.log(1 + (len(self.docs) - n + .5) / (n + .5)) for w, n in df.items()}

    def top(self, q, k=30):
        s = [sum(self.idf.get(w, 0) * t[w] * 2.2 / (t[w] + 1.2 * (.25 + .75 * n / self.avg)) for w in set(words(q)) if w in t) for t, n in zip(self.tf, self.len)]
        return [self.docs[i] for i in sorted(range(len(s)), key=lambda i: -s[i])[:k] if s[i] > 0]


_search = {}


def rag(cat, talk, use) -> dict:
    """Retrieve the 30 best catalog lines, then one model call."""
    s = _search.setdefault(id(cat), Search(cat))
    found = s.top(" ".join(t for who, t in talk if who == "shop"))
    text = "\n".join(f"{who.upper()}: {t}" for who, t in talk)
    return last_json(ask(RULES + "\n\n" + FINAL, "Catalog lines:\n" + "\n".join(found) + "\n\nConversation:\n" + text, use))


TOOLS = f"""You work in steps. In each step answer with one JSON object, either a tool call or the final answer.
{{"tool": "car", "make": ..., "model": ..., "year": ...}}  the series of this car: its trims, engines, drives, brake sizes, and the month of a change in the series
{{"tool": "parts", "make": ..., "model": ..., "year": ..., "part_type": ...}}  every part of this type for this series, with the conditions under which it fits
{{"tool": "number", "number": ...}}  one part number: its type, which cars it fits, and what replaced it
Makes and models: {json.dumps(MODELS)}. Part types: {json.dumps(list(TYPES))}.
When you know enough, """ + FINAL[0].lower() + FINAL[1:]


def tool(cat, a):
    if a["tool"] == "number":
        n, way = current(cat, str(a.get("number")))
        return dict(current_number=n, replaced=way, part=cat["parts"].get(n), fits=[f for f in cat["fits"] if f["part"] == n]) if n else "not in the catalog"
    same = lambda c: c["make"] == a.get("make") and c["model"] == a.get("model") and c["first"] <= int(a.get("year") or 0) <= c["last"]
    if a["tool"] == "car":
        return next((c for c in cat["cars"] if same(c)), "not in the catalog")
    return [dict(f, **cat["parts"][f["part"]]) for f in cat["fits"] if same(f) and cat["parts"][f["part"]]["type"] == a.get("part_type")] or "nothing listed"


def tools(cat, talk, use, steps=8) -> dict:
    """The model chooses tools freely and works out the answer itself."""
    text = "\n".join(f"{who.upper()}: {t}" for who, t in talk)
    log = ""
    for _ in range(steps):
        a = last_json(ask(RULES + "\n\n" + TOOLS, f"Conversation:\n{text}\n\nYour steps so far:\n{log or 'none'}\n\nNext step:", use))
        if "tool" not in a:
            return a
        try:
            r = tool(cat, a)
        except (KeyError, ValueError, TypeError) as e:
            r = f"error: {e}"
        log += f"\nCALL {json.dumps(a)}\nRESULT {json.dumps(r)}\n"
    return dict(say="", parts=[], ask=False, fits=None)
