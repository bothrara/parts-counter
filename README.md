# parts-counter

A repair shop writes: "need rear pads for a 12 corso". Which part fits? It may depend on the engine, the drive, the brake size or the month the car
was built. A chat assistant that guesses sends the wrong part, and one that asks about everything is slower than a phone call.

This assistant finds the part that fits, and asks a question **only when the answer depends on it**.

**The catalog is invented** (4 made-up car brands, 36 car series, 2,276 parts) and the shop messages were written by a language model.

## Results

269 conversations and the same catalog for every design. All of them use the same small model (`claude-haiku-4-5`) except where noted. A simulated mechanic answers questions from the true data of
the car. The hard set adds a second car mentioned in passing, a detail corrected in the same message, shop slang, and badly misspelled names.

| Design | Normal set (151) | Hard set (118) | Wrong part offered | Needless question | Needed question skipped |
|---|---|---|---|---|---|
| Search the catalog (BM25, 30 lines), then one model call | 101 (67%) | 66 (56%) | 34 | 72 | 16 |
| Agent that uses three catalog tools as it likes | 133 (88%) | 105 (89%) | 16 | 29 | 17 |
| The same agent with a larger model (`claude-sonnet-5-6`) | 150 (99%) | 118 (100%) | 1 | 0 | 0 |
| **Model reads the message, code picks the part (this project)** | 151 (100%) | 118 (100%) | 0 | 0 | 0 |

"Wrong part" also counts a "yes, it fits" when it does not.

The useful finding is where to put the line between the model and the code. The small model reads messy messages almost perfectly. It is much worse at applying four
fitment conditions to a table, and it does not notice when it gets that wrong. A larger model can do both, but it takes 3.3 model calls per conversation instead of 1.3, each at a
higher price. With the split, the small model is enough, and it is impossible for a reply to show a part that the rules did not choose.

A full score does **not** mean the problem is solved. The messages are short and were written by a model from clean facts, and real catalogs are bigger and have
errors in them.

## How it works

```mermaid
flowchart LR
  A[shop message] --> B[model fills a form: car, part, number]
  B --> C{are the year and part number really in the message, and are all values known?}
  C -->|no, up to 3 readings| B
  C -->|yes| D[code lists every version of the car that is still possible]
  D -->|one answer for all| E[part, price, stock]
  D -->|answers differ| F[the question that settles most]
```

* **Reading** (`assistant.py`): the model fills a form and must leave out what the shop did not say. Code rejects a year or part number that is not in the text.
* **Fitting** (`fitment.py`): code lists every version of the car that agrees with what is known. If all of them take the same part, no question is needed, even
  when the engine is unknown. If not, it asks about the detail that leaves the fewest answers open.
* **Reply**: the text is put together by code, so a part number, price or stock level is always the one in the catalog.
* **Old numbers** are followed to the part sold today, also over two steps.
* **MCP server** (`server.py`): `find_part`, `check_fit` and `look_up_number`, for any chat platform that supports MCP. It returns the question to ask when a
  detail is missing. A model behind such a platform can still ignore that, which the graph above cannot.

## Why I trust the scores

`key.py` works out the right answers and shares no code with `fitment.py`: it lists every real car month by month and tests each catalog row on it. Two tests compare
both on 1,500 random questions each. A stronger model checked that every message contains its facts and nothing else about the car, and 11 of 280 messages
that never passed were left out. I developed on two other sets.

Two things changed after I first saw results on the normal set. A model reply with a list instead of one part type crashed a run, so values that are lists are now sent back.
And the grading was too strict with the two other designs: it ignored a correct "no" if the talk went on about other parts, and it gave no second try when a reply could not be read. I
fixed both and ran everything again.

## Run it

```bash
pip install -e ".[dev]"
pytest -q                                                    # no model needed
python -m counter.server                                     # MCP server over stdio
python -m counter.bench --run split tools rag                # needs the Claude Code command line, signed in
```

## Limits

* One shop, one part per message. No orders, returns, VIN lookup or license plates.
* The comparison designs are my own versions of common patterns. Better prompts or a different search would raise their scores.
* The MCP server has no login, so it should only run next to the program that uses it.
* The time per reply includes starting a command line program for every model call. I did not measure real latency.

Built with Claude Code.
