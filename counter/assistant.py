"""The assistant: a model reads what the shop writes, code decides which part fits, and a graph connects the two."""
from __future__ import annotations

import json
import re
from typing import TypedDict

from langgraph.graph import END, StateGraph

from .catalog import ENGINES, MODELS, TYPES
from .fitment import _month, check, find
from .llm import ask, last_json

FIELDS = ("make", "model", "year", "engine", "drive", "trim", "brakes", "built")
READ = f"""You read messages from car repair shops to a parts seller. Report what the shop has said so far. Do not guess and do not add facts.

Answer with one JSON object:
{{"task": "find" or "check", "part_type": ..., "number": ..., "make": ..., "model": ..., "year": ..., "engine": ..., "drive": ..., "trim": ..., "brakes": ..., "built": ...}}

task: "check" if the shop asks whether one given part number fits a car, otherwise "find".
part_type: one of {json.dumps(list(TYPES))}, or the shop's own words if none of them is meant. Use null if only a number is given.
number: a part number the shop wrote, exactly as written, or null.
make and model: from {json.dumps(MODELS)}. A misspelled name is still that name. If only the model is given, fill in its make.
year: the model year as a number.
engine: one of {json.dumps(ENGINES)}. "2.0T" or "two liter turbo" is "2.0 turbo". "hybrid" is "1.6 hybrid". "V6" is "3.0 V6".
drive: "FWD" or "AWD". trim: "Base", "Touring" or "Sport".
brakes: size of the front rotors, like "320 mm". built: build month as "YYYY-MM", only if the shop gives a month.
Use null for everything that the shop has not said."""


class State(TypedDict, total=False):
    cat: dict
    talk: list                                               # [("shop", text), ("counter", text), ...]
    use: dict
    know: dict
    issues: list
    reads: int
    result: dict
    reply: dict


def script(talk) -> str:
    return "\n".join(f"{who.upper()}: {text}" for who, text in talk)


def read(s: State) -> dict:
    note = "\n\nYour last answer had problems:\n- " + "\n- ".join(s["issues"]) + "\nRead again and answer with the full JSON." if s.get("issues") else ""
    try:
        k = last_json(ask(READ, script(s["talk"]) + note, s["use"]))
    except ValueError as e:
        return dict(know={}, issues=[str(e)], reads=s.get("reads", 0) + 1)
    return dict(know=k, reads=s.get("reads", 0) + 1, issues=problems(k, s["talk"]))


def problems(k: dict, talk) -> list[str]:
    """Things code can verify: numbers must be in the text, and every value must be one the catalog knows."""
    said = " ".join(t for who, t in talk if who == "shop").upper()
    flat, out = re.sub(r"[^A-Z0-9]", "", said), []
    lists = [f for f, v in k.items() if isinstance(v, (list, dict))]
    if lists:
        return [f"{f} must be one value or null, not a list" for f in lists]
    if k.get("year") and str(k["year"])[-2:] not in said:
        out.append(f"the year {k['year']} is not in the messages")
    if k.get("number") and re.sub(r"[^A-Z0-9]", "", str(k["number"]).upper()) not in flat:
        out.append(f"the part number {k['number']} is not in the messages")
    if k.get("model") and k["model"] not in MODELS.get(k.get("make"), []):
        out.append(f"{k.get('make')} {k['model']} is not a make and model in the list")
    for f, ok in (("engine", ENGINES), ("drive", ["FWD", "AWD"]), ("trim", ["Base", "Touring", "Sport"])):
        if k.get(f) and k[f] not in ok:
            out.append(f"{f} must be one of {ok} or null")
    if k.get("built") and not _month(k["built"]):
        out.append("built must be a month as YYYY-MM or null")
    if k.get("brakes") and not re.search(r"\d{3}", str(k["brakes"])):
        out.append("brakes must be a size in mm or null")
    return out


def decide(s: State) -> dict:
    k = {f: v for f, v in s["know"].items() if not isinstance(v, (list, dict))}
    if k.get("brakes"):
        k["brakes"] = re.search(r"\d{3}", str(k["brakes"]))[0] + " mm" if re.search(r"\d{3}", str(k["brakes"])) else None
    if k.get("task") == "check" and k.get("number"):
        return dict(result=check(s["cat"], k, k["number"]) | dict(task="check"))
    if k.get("number") and not k.get("part_type"):           # "do you still have 123?" without a car
        from .fitment import current
        n, way = current(s["cat"], k["number"])
        return dict(result=dict(status="answer", parts=[n], qty=None, replaced=way, task="find") if n else dict(status="none", why=f"{k['number']} is not in the catalog", task="find"))
    return dict(result=find(s["cat"], k, k.get("part_type")) | dict(task="find"))


def reply(s: State) -> dict:
    """The words come from code too, so a part number or a price in a message is always the one from the catalog."""
    r, P = s["result"], s["cat"]["parts"]
    line = lambda p: f"{p} ({P[p]['brand']}, ${P[p]['price']:.2f}, " + (", ".join(f"{n} in {b}" for b, n in P[p]["stock"].items() if n) or "not in stock") + ")"
    out = dict(parts=[], ask=False, fits=None)
    if r["status"] == "ask":
        out |= dict(ask=True, say=r["question"])
    elif r["status"] == "answer":
        out |= dict(parts=r["parts"], say=(f"That number was replaced. " if r.get("replaced") else "") + (f"This car needs {r['qty']}. " if r.get("qty") else "") + "; ".join(map(line, r["parts"])))
    elif r["status"] in ("yes", "no"):
        was = f" (it replaces {r['replaced'][0]})" if r.get("replaced") else ""
        out |= dict(fits=r["status"] == "yes", say=f"{'Yes' if r['status'] == 'yes' else 'No'}, {r['part']}{was} {'fits' if r['status'] == 'yes' else 'does not fit'} this car."
                    + (" These fit: " + "; ".join(map(line, r["instead"])) if r["status"] == "no" and r.get("instead") else ""))
    else:
        out |= dict(say=r["why"] + ".")
    return dict(reply=out)


def build():
    g = StateGraph(State)
    for f in (read, decide, reply):
        g.add_node(f.__name__, f)
    g.set_entry_point("read")
    g.add_conditional_edges("read", lambda s: "read" if s["issues"] and s["reads"] < 3 else "decide", ["read", "decide"])
    g.add_edge("decide", "reply")
    g.add_edge("reply", END)
    return g.compile()


GRAPH = build()


def split(cat, talk, use) -> dict:
    return GRAPH.invoke(dict(cat=cat, talk=talk, use=use))["reply"]
