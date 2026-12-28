"""Test conversations. Code draws the car and the request first, then a model writes the message the way a shop would."""
from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor

from . import key
from .catalog import ENGINES, TYPES
from .fitment import find
from .llm import MODEL, ask, last_json

WRITER = """You write one short message from a car mechanic to a parts seller, the way busy mechanics type: abbreviations, lower case, small typos, no greeting or a very short one.
Use every fact you are given and no other fact about the car. Never correct a part number: copy it exactly. Do not mention that something is unknown. Styles differ: some are one line, some are chatty.
Common words are fine: pads, LCA, plugs, 2.0T, hybrid, all wheel, '14. Answer with the message only."""
JUDGE = """Compare a message with the facts it should contain. It is good if every fact is there in some recognizable form (abbreviations and typos are fine), the request is the same, and it says nothing else about the car
(no extra engine, trim, drive, brake size, build month or year). If the instructions ask for something special, such as a second car, a correction, slang or misspelling, that must be done as described,
and a careful parts seller must still be able to tell what is meant. Answer with JSON: {"ok": true or false, "why": "..."}"""
TWISTS = {
    "other car": "The mechanic also mentions a different car that is NOT the one the request is about, with these details: {other}. It must be clear from the sentence which car the request is about.",
    "correction": "The mechanic first writes a wrong value and then corrects it in the same message, in natural words. Wrong first: {wrong}. The facts above are the corrected, final values.",
    "slang": "The mechanic never uses the catalog name of the part. Use shop slang or a description of what it does that still means exactly this part, including front or rear if the name has it.",
    "misspelled": "The mechanic misspells the make and the model badly, by ear, but they can still be recognized. The year and all numbers are right."}
STRONG = "claude-sonnet-5-6"


def draw(cat, rng, i):
    g = rng.choice(cat["cars"])
    o = rng.choice(g["options"])
    y = rng.randint(g["first"], g["last"])
    m = rng.randint(1, 12)
    car = dict(make=g["make"], model=g["model"], year=y, **o, built=f"{y}-{m:02d}")
    kind = ["plain", "missing", "missing", "extra", "check", "check", "old", "absent"][i % 8]
    t = rng.choice(list(TYPES))
    base = ("make", "model", "year")
    if kind == "absent":                                     # a car or a part the catalog does not have
        if rng.random() < .5:
            car["year"] = rng.choice([2003, 2004, 2005])
            car["built"] = f"{car['year']}-05"
        else:
            t = rng.choice(["clutch kit", "tail light", "power steering pump", "radiator hose"])
        return kind, car, dict(task="find", part_type=t), [*base, "engine"]
    if kind in ("plain", "missing", "extra"):
        full = find(cat, car, t)
        for _ in range(400):
            show = [k for k in ("engine", "drive", "trim", "brakes", "built") if rng.random() < (.55 if kind == "plain" else .25)]
            st = find(cat, {k: car[k] for k in (*base, *show)}, t)["status"]
            if full["status"] == "answer" and (st == "ask") == (kind == "missing") and not (kind == "extra" and len(show) > 1):
                return kind, car, dict(task="find", part_type=t), [*base, *show]
            t = rng.choice(list(TYPES))
            full = find(cat, car, t)
        return draw(cat, rng, i)
    right = find(cat, car, t)
    if right["status"] != "answer":
        return draw(cat, rng, i)
    near = [f["part"] for f in cat["fits"] if f["make"] == g["make"] and f["model"] == g["model"] and cat["parts"][f["part"]]["type"] == t and f["part"] not in right["parts"]]
    n = rng.choice(near) if near and rng.random() < .55 else rng.choice(right["parts"])
    if kind == "old":
        olds = [a for a, b in cat["replaced_by"].items() if b in cat["parts"] and any(f["part"] == b and f["make"] == g["make"] and f["model"] == g["model"] for f in cat["fits"])]
        if not olds:
            return draw(cat, rng, i)
        n = rng.choice(olds)
    return kind, car, dict(task="check", number=n), [*base, *[k for k in ("engine", "drive", "trim") if rng.random() < .6]]


def make(cat, n, seed, hard=False):
    rng = random.Random(seed)
    todo = [draw(cat, rng, i) for i in range(n)]
    twists = []
    for i, (kind, car, want, show) in enumerate(todo):
        t = list(TWISTS)[i // 8 % 4] if hard else None
        if t == "slang" and want["task"] == "check":
            t = "misspelled"
        o = rng.choice([g for g in cat["cars"] if g["model"] != car["model"]])
        other = dict(rng.choice(o["options"]), make=o["make"], model=o["model"], year=rng.randint(o["first"], o["last"]))
        wrong = {"year": car["year"] + rng.choice([-3, -2, -1, 1, 2])}
        for k, values in (("engine", ENGINES), ("drive", ["FWD", "AWD"]), ("trim", ["Base", "Touring", "Sport"])):
            if k in show and rng.random() < .6:
                wrong = {k: rng.choice([v for v in values if v != car[k]])}
        twists.append((t, TWISTS[t].format(other=json.dumps({k: other[k] for k in ("make", "model", "year", "engine")}), wrong=json.dumps(wrong))) if t else (None, ""))

    def one(x):
        (kind, car, want, show), (twist, how) = x
        facts = {k: car[k] for k in show}
        if "brakes" in facts:
            facts["front rotor size"] = facts.pop("brakes")
        if "built" in facts:
            facts["build month"] = facts.pop("built")
        req = f"asks for: {want['part_type']}" if want["task"] == "find" else f"asks whether part number {want['number']} fits this car"
        prompt = f"Facts: {json.dumps(facts)}\nThe mechanic {req}" + (f"\n{how}" if how else "")
        for _ in range(4):
            text = ask(WRITER, prompt, {}, model=STRONG if hard else MODEL).strip().strip('"')
            if last_json(ask(JUDGE, f"{prompt}\n\nMessage: {text}", {}, model=STRONG)).get("ok"):
                return dict(kind=kind, twist=twist, car=car, want=want, said=show, text=text)
        return None
    with ThreadPoolExecutor(8) as ex:
        out = [c for c in ex.map(one, zip(todo, twists)) if c]
    for c in out:
        c["truth"] = key.truth(cat, c["car"], c["want"])
        c["must_ask"] = key.must_ask(cat, {k: c["car"][k] for k in c["said"]}, c["want"])
    return out
