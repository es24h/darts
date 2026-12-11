# Darts World Championship schedule

A day-by-day page of the PDC World Darts Championship 2026/27: every afternoon and evening session with its matches, in Amsterdam time. Matches whose players aren't known yet show both possible players, e.g. `Nathan Aspinall/Jimmy van Schie – Luke Woodhouse/Ben Robb`.

Served by GitHub Pages from `docs/`.

## How it updates

A scheduled Claude task runs every night after the evening session. It looks up the day's results and any newly announced order of play, updates the data files, runs `build.py` and pushes. The page is rebuilt from the data every time, so later rounds fill in automatically as results come in.

## Data

- `data/draw.json` – the round-one draw in bracket order (`R1-1` … `R1-64`) and the seeds
- `data/schedule.json` – every session (UK times); `matches` lists match ids in order of play, empty until the PDC announces it
- `data/results.json` – match id → score in sets, e.g. `"R1-3": "3-1"` (first number = player listed first), or `"w/o:Name"` for a walkover

Match ids: `R1-1..64`, `R2-1..32`, `R3-1..16`, `R4-1..8`, `QF-1..4`, `SF-1..2`, `F-1`. Match *k* of a round is between the winners of matches *2k−1* and *2k* of the round before.

## By hand

    python build.py --check   # validate the data
    python build.py           # write docs/index.html
