import asyncio
import random

import pytest

from counter import assistant, key
from counter.catalog import TYPES, build
from counter.fitment import check, current, find

CAT = build()


def random_question(r):
    g = r.choice(CAT["cars"])
    y = r.randint(g["first"], g["last"])
    car = dict(r.choice(g["options"]), make=g["make"], model=g["model"], year=y, built=f"{y}-{r.randint(1, 12):02d}")
    said = {k: car[k] for k in ("make", "model", "year")} | {k: car[k] for k in ("engine", "drive", "trim", "brakes", "built") if r.random() < .35}
    return car, said


def test_find_agrees_with_the_separate_answer_key():
    r = random.Random(3)
    for _ in range(1500):
        car, said = random_question(r)
        t = r.choice(list(TYPES))
        got = find(CAT, said, t)
        want = dict(task="find", part_type=t)
        assert (got["status"] == "ask") == key.must_ask(CAT, said, want)
        if got["status"] != "ask":
            assert sorted(got.get("parts", [])) == key.truth(CAT, car, want)


def test_check_agrees_with_the_separate_answer_key():
    r = random.Random(4)
    for _ in range(1500):
        car, said = random_question(r)
        near = [f["part"] for f in CAT["fits"] if f["model"] == car["model"]]
        n = r.choice(near)
        n = next((a for a, b in CAT["replaced_by"].items() if b == n), n)
        got = check(CAT, said, n)
        want = dict(task="check", number=n)
        assert (got["status"] == "ask") == key.must_ask(CAT, said, want)
        if got["status"] != "ask":
            assert (got["status"] == "yes") == key.truth(CAT, car, want)


def test_questions_always_lead_to_an_answer():
    r = random.Random(5)
    for _ in range(400):
        car, said = random_question(r)
        t = r.choice(list(TYPES))
        for _ in range(5):
            got = find(CAT, said, t)
            if got["status"] != "ask":
                break
            said[got["field"]] = car[got["field"]]
        assert got["status"] != "ask"


def test_replaced_numbers_lead_to_the_one_sold_today():
    twice = next(a for a, b in CAT["replaced_by"].items() if b in CAT["replaced_by"])
    n, way = current(CAT, twice.lower()[:2] + " " + twice.lower()[2:])
    assert n in CAT["parts"] and len(way) == 2


def test_unknown_things_are_not_guessed():
    assert find(CAT, dict(make="Norvane", model="Arden", year=2003), "oil filter")["status"] == "none"
    assert find(CAT, dict(make="Norvane", model="Arden", year=2014), "clutch kit")["status"] == "none"
    assert check(CAT, dict(make="Norvane", model="Arden", year=2014), "ZZ99999")["status"] == "none"


def test_a_reading_with_an_invented_number_is_sent_back(monkeypatch):
    answers = iter(['{"task":"check","number":"OD10008","make":"Norvane","model":"Arden","year":2014}', '{"task":"check","number":"OD10007","make":"Norvane","model":"Arden","year":2014}'])
    seen = []
    monkeypatch.setattr(assistant, "ask", lambda system, prompt, use: seen.append(prompt) or next(answers))
    r = assistant.split(CAT, [("shop", "does OD-10007 fit a 14 Norvane Arden")], {})
    assert "OD10008 is not in the messages" in seen[1]
    assert r["fits"] is False                                 # OD10007 is for cars built before 2013-05


def test_prices_and_stock_in_a_reply_come_from_the_catalog(monkeypatch):
    monkeypatch.setattr(assistant, "ask", lambda *a: '{"task":"find","part_type":"front brake pads","make":"Norvane","model":"Arden","year":2010}')
    r = assistant.split(CAT, [("shop", "front pads 2010 Norvane Arden")], {})
    assert "OD10007 (Orrin, $67.76, 2 in Chicago, 8 in Oak Brook, 2 in Joliet)" in r["say"]


def test_mcp_tools():
    pytest.importorskip("mcp")
    from counter import server
    names = {t.name for t in asyncio.run(server.app.list_tools())}
    assert names == {"find_part", "check_fit", "look_up_number"}
    r = server.find_part("front brake pads", "Norvane", "Arden", 2013)
    assert r["status"] == "ask" and r["field"] == "built"
    assert server.find_part("front brake pads", "Norvane", "Arden", 2013, built="2013-02")["parts"][0]["price"] > 0


def test_a_list_instead_of_one_part_type_does_not_crash(monkeypatch):
    monkeypatch.setattr(assistant, "ask", lambda *a: '{"task":"find","part_type":["oil filter","air filter"],"make":"Norvane","model":"Arden","year":2010}')
    r = assistant.split(CAT, [("shop", "filters 2010 Norvane Arden")], {})
    assert r["parts"] == []
