"""MCP server, so any chat platform that speaks MCP can use the fitment rules: python -m counter.server"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .catalog import load
from .fitment import check, current, find

app = MCPServer("parts-counter", instructions="Use these tools for every question about which part fits a car. If a tool returns status 'ask', put its question to the user and call it again. Never name a part that a tool did not return.")
CAT = load()


def known(**k):
    return {a: b for a, b in k.items() if b}


def details(numbers):
    return [CAT["parts"][n] for n in numbers]


@app.tool()
def find_part(part_type: str, make: str = "", model: str = "", year: int = 0, engine: str = "", drive: str = "", trim: str = "", brakes: str = "", built: str = "") -> dict:
    """Find the parts that fit a car. Leave out what the user did not say. brakes: front rotor size like '320 mm'. built: 'YYYY-MM'. Returns parts, a question to ask, or the reason nothing fits."""
    r = find(CAT, known(make=make, model=model, year=year, engine=engine, drive=drive, trim=trim, brakes=brakes, built=built), part_type)
    return r | dict(parts=details(r["parts"])) if r["status"] == "answer" else r


@app.tool()
def check_fit(number: str, make: str = "", model: str = "", year: int = 0, engine: str = "", drive: str = "", trim: str = "", brakes: str = "", built: str = "") -> dict:
    """Check whether one part number fits a car: yes, no, or a question to ask. Old numbers are followed to the one sold today."""
    r = check(CAT, known(make=make, model=model, year=year, engine=engine, drive=drive, trim=trim, brakes=brakes, built=built), number)
    return r | dict(instead=details(r["instead"])) if r.get("instead") else r


@app.tool()
def look_up_number(number: str) -> dict:
    """What a part number is, its price and stock by branch, the cars it fits, and what replaced it."""
    n, way = current(CAT, number)
    return dict(part=CAT["parts"][n], replaced=way, fits=[f for f in CAT["fits"] if f["part"] == n]) if n else dict(error=f"{number} is not in the catalog")


if __name__ == "__main__":
    app.run()
