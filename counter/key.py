"""The answer key for tests and benchmarks. It shares no code with fitment.py: it lists every real car month by month and tests each catalog row on it."""
from __future__ import annotations


def every_car(cat, make, model, year):
    for g in cat["cars"]:
        if (g["make"], g["model"]) == (make, model) and year in range(g["first"], g["last"] + 1):
            for o in g["options"]:
                for m in range(1, 13):
                    yield dict(o, make=make, model=model, year=year, built=f"{year}-{m:02d}")


def row_fits(row, car):
    if (row["make"], row["model"]) != (car["make"], car["model"]) or not row["first"] <= car["year"] <= row["last"]:
        return False
    for k in ("engine", "drive", "brakes"):
        if k in row and row[k] != car[k]:
            return False
    if "built" in row:
        word, month = row["built"].split()
        return car["built"] < month if word == "before" else car["built"] >= month
    return True


def parts_for(cat, car, part_type):
    return {r["part"] for r in cat["fits"] if cat["parts"][r["part"]]["type"] == part_type and row_fits(r, car)}


def newest(cat, number):
    while number in cat["replaced_by"]:
        number = cat["replaced_by"][number]
    return number


def must_ask(cat, said, want):
    """True if two cars that agree with everything said would get different answers."""
    answers = set()
    for car in every_car(cat, said["make"], said["model"], said["year"]):
        if all(car[k] == v for k, v in said.items()):
            if want["task"] == "find":
                answers.add(frozenset(parts_for(cat, car, want["part_type"])))
            else:
                n = newest(cat, want["number"])
                answers.add(n in parts_for(cat, car, cat["parts"][n]["type"]))
    return len(answers) > 1


def truth(cat, car, want):
    if want["task"] == "find":
        return sorted(parts_for(cat, car, want["part_type"]))
    n = newest(cat, want["number"])
    return n in parts_for(cat, car, cat["parts"][n]["type"])
