"""The part of the assistant that must never guess. Plain code over the catalog: no model is involved here."""
from __future__ import annotations

import re

from .catalog import TYPES

ASK = ["engine", "drive", "trim", "brakes", "built"]         # easiest question for a mechanic first
QUESTION = {"engine": "Which engine does it have", "drive": "Is it FWD or AWD", "trim": "Which trim is it", "brakes": "What size are the front rotors",
            "built": "What is the build month on the door sticker"}


def _month(s) -> str | None:
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})\s*", str(s or ""))
    return f"{m[1]}-{int(m[2]):02d}" if m and 1 <= int(m[2]) <= 12 else None


def current(cat: dict, number: str) -> tuple[str | None, list[str]]:
    """Follows replaced numbers to the one sold today. Returns it and the numbers on the way."""
    n, way = re.sub(r"[^A-Z0-9]", "", number.upper()), []
    while n in cat["replaced_by"]:
        way.append(n)
        n = cat["replaced_by"][n]
    return (n if n in cat["parts"] else None), way


def cars(cat: dict, know: dict) -> tuple[dict | None, list[dict]]:
    """The series this car belongs to, and every version of it that agrees with what is known."""
    g = next((c for c in cat["cars"] if c["make"] == know.get("make") and c["model"] == know.get("model") and c["first"] <= int(know.get("year") or 0) <= c["last"]), None)
    if not g:
        return None, []
    built = _month(know.get("built"))
    sides = [("from" if built >= g["change"] else "before")] if built else \
        ["before"] if int(know["year"]) < int(g["change"][:4]) else ["from"] if int(know["year"]) > int(g["change"][:4]) else ["before", "from"]
    left = [o | {"built": f"{s} {g['change']}"} for o in g["options"] for s in sides if all(know.get(k) in (None, o[k]) for k in ("engine", "drive", "trim", "brakes"))]
    return g, left


def fitting(cat: dict, know: dict, car: dict, part_type: str) -> frozenset:
    return frozenset(f["part"] for f in cat["fits"] if f["make"] == know["make"] and f["model"] == know["model"] and f["first"] <= int(know["year"]) <= f["last"]
                     and cat["parts"][f["part"]]["type"] == part_type and all(f.get(k) in (None, car[k]) for k in ("engine", "drive", "brakes", "built")))


def find(cat: dict, know: dict, part_type: str) -> dict:
    """answer, ask, or none. It asks only if the open detail changes the part, and it picks the question that settles most."""
    if part_type not in TYPES:
        return dict(status="none", why=f"{part_type!r} is not a part type in the catalog")
    for k, q in (("make", "What make is the car"), ("model", "Which model is it"), ("year", "What year is it")):
        if not know.get(k):
            return dict(status="ask", field=k, question=q + "?", choices=[])
    g, left = cars(cat, know)
    if not g:
        return dict(status="none", why=f"The catalog has no {know['year']} {know['make']} {know['model']}")
    if not left:
        return dict(status="none", why="No version of this car has that combination. Please check the engine, trim and drive", conflict=True)
    sets = {}
    for c in left:
        sets.setdefault(fitting(cat, know, c, part_type), []).append(c)
    if len(sets) == 1:
        ps = next(iter(sets))
        if not ps:
            return dict(status="none", why=f"No {part_type} is listed for this car")
        qty = next(f["qty"] for f in cat["fits"] if f["part"] in ps and f["make"] == know["make"] and f["model"] == know["model"])
        return dict(status="answer", parts=sorted(ps, key=lambda p: cat["parts"][p]["price"]), qty=qty)

    def still_open(k):
        """How many different answers are left, on average, once this detail is known."""
        groups = {}
        for s, cs in sets.items():
            for c in cs:
                groups.setdefault(c[k], set()).add(s)
        n = {v: sum(c[k] == v for c in left) for v in groups}
        return sum(len(groups[v]) * n[v] for v in groups) / len(left)
    field = min((k for k in ASK if not know.get(k) and len({c[k] for c in left}) > 1), key=lambda k: (still_open(k), ASK.index(k)))
    choices = sorted({c[field] for c in left})
    return dict(status="ask", field=field, question=f"{QUESTION[field]}? ({', '.join(choices)})", choices=choices)


def check(cat: dict, know: dict, number: str) -> dict:
    """Does this part number fit this car? yes, no, ask or none."""
    n, way = current(cat, number)
    if not n:
        return dict(status="none", why=f"{number} is not in the catalog")
    r = find(cat, know, cat["parts"][n]["type"])
    if r["status"] == "ask" and know.get("make") and know.get("model") and know.get("year"):
        _, left = cars(cat, know)
        fits = {n in fitting(cat, know, c, cat["parts"][n]["type"]) for c in left}
        if len(fits) == 1:                                    # the open detail does not matter for this number
            return dict(status="yes" if fits.pop() else "no", part=n, replaced=way)
    if r["status"] == "answer":
        return dict(status="yes" if n in r["parts"] else "no", part=n, replaced=way, instead=r["parts"])
    if r["status"] == "none" and not r.get("conflict"):
        return dict(status="no", part=n, replaced=way, why=r["why"])
    return r | dict(part=n, replaced=way)
