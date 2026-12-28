"""An invented parts catalog: car makes, what each car can be fitted with, and which part fits which car.

Real catalogs work the same way. A part fits a model and a range of years, often only with one engine, one brake size, one drive
type or cars built after a certain month. All makes, models and part numbers here are made up.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

MODELS = {"Norvane": ["Arden", "Skye", "Tarn"], "Castellan": ["Rook", "Bastion", "Page"], "Veyra": ["Lumen", "Corso", "Halo"], "Tamsin": ["Fell", "Brook", "Drift"]}
ENGINES = ["1.6 hybrid", "2.0 turbo", "2.5", "3.0 V6"]
TYPES = {  # what a part may depend on, how many a car needs, price
    "front brake pads": (["brakes", "built"], 1, 62), "rear brake pads": (["brakes", "drive"], 1, 54), "front brake rotor": (["brakes"], 2, 88), "rear brake rotor": (["brakes", "drive"], 2, 79),
    "oil filter": (["engine"], 1, 11), "air filter": (["engine", "built"], 1, 24), "spark plug": (["engine"], 4, 14), "alternator": (["engine", "built"], 1, 310),
    "water pump": (["engine"], 1, 145), "front wheel bearing": (["drive"], 2, 96), "rear wheel bearing": (["drive", "brakes"], 2, 92), "front lower control arm": (["drive", "built"], 2, 128),
    "battery": (["engine"], 1, 189), "cabin filter": ([], 1, 19), "front wiper blade": ([], 2, 17)}
BRANDS = [("Orrin", 1.0), ("Kestner", 1.35), ("Dalewerk", .72)]
BRANCHES = ["Chicago", "Oak Brook", "Joliet"]


def build(seed=21) -> dict:
    r = random.Random(seed)
    cars, fits, parts, old = [], [], {}, {}
    n = 0
    for make, models in MODELS.items():
        for model in models:
            y = r.randint(2008, 2011)
            while y < 2025:
                last = min(y + r.randint(4, 7), 2026)
                engines = sorted(r.sample(ENGINES, r.choice([1, 2, 2, 3])), key=ENGINES.index)
                change = f"{r.randint(y + 1, last - 1)}-{r.randint(3, 10):02d}"          # a change in the middle of the series
                small, large = r.choice([(280, 320), (296, 330), (300, 345)])
                gen = dict(make=make, model=model, first=y, last=last, change=change, options=[])
                for trim in ["Base", "Touring", "Sport"]:
                    for e in engines:
                        if trim == "Base" and e == "3.0 V6" and len(engines) > 1 or trim == "Sport" and e == engines[0] and len(engines) > 1:
                            continue
                        for d in (["FWD"] if trim == "Base" else ["FWD", "AWD"] if trim == "Touring" else ["AWD"]):
                            gen["options"].append(dict(trim=trim, engine=e, drive=d, brakes=f"{large if trim == 'Sport' or e == '3.0 V6' else small} mm"))
                cars.append(gen)
                values = {k: sorted({o[k] for o in gen["options"]}) for k in ("engine", "drive", "brakes")} | {"built": ["before", "from"]}
                for t, (may, qty, price) in TYPES.items():
                    if r.random() < .05:
                        continue                                                          # not carried for this car
                    on = [k for k in may if len(values[k]) > 1 and r.random() < .7]
                    combos = [{}]
                    for k in on:
                        combos = [c | {k: v} for c in combos for v in values[k]]
                    for c in combos:
                        for brand, f in r.sample(BRANDS, r.choice([1, 2, 2, 3])):
                            n += 1
                            pn = f"{brand[0]}{r.choice('ABCDEFGHJK')}{10000 + n * 7}"
                            parts[pn] = dict(part=pn, type=t, brand=brand, price=round(price * f * r.uniform(.85, 1.2), 2), stock={b: r.choice([0, 0, 1, 2, 4, 8]) for b in BRANCHES})
                            rule = {k: v for k, v in c.items() if k != "built"}
                            if "built" in c:
                                rule["built"] = f"{c['built']} {change}"
                            fits.append(dict(part=pn, make=make, model=model, first=y, last=last, qty=qty, **rule))
                            if r.random() < .15:
                                prev = f"{brand[0]}{r.choice('ABCDEFGHJK')}{2000 + n}"
                                old[prev] = pn
                                if r.random() < .3:
                                    old[f"{brand[0]}{r.choice('ABCDEFGHJK')}{900 + n}X"] = prev
                y = last + 1
    return dict(cars=cars, fits=fits, parts=parts, replaced_by=old)


def load(path="data/catalog.json") -> dict:
    p = Path(path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(build()))
    return json.loads(p.read_text())
