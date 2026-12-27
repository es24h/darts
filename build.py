#!/usr/bin/env python3
"""Build the darts schedule page (docs/index.html) from the files in data/.

    data/draw.json      round-one draw in bracket order (R1-1 .. R1-64) and seeds
    data/schedule.json  sessions (UK times); 'matches' = match ids in order of play
    data/results.json   match id -> score in sets, e.g. "3-1" (first number belongs
                        to the player listed first), or "w/o:Name" for a walkover

Match ids: R1-1..64, R2-1..32, R3-1..16, R4-1..8, QF-1..4, SF-1..2, F-1.
Match k of a round is played between the winners of matches 2k-1 and 2k of the
round before (R2-1 = winner R1-1 v winner R1-2, and so on).

Sessions with more than one round (e.g. 1 x R3 + 2 x R4): the earlier round is
always played first. 'matches' may therefore list just the earlier round(s) while
the rest is unannounced. If even those are missing, the build fills them in by
itself once the only ties of that round without a session must be the ones here.
The later round then shows "order of play not announced yet".

Usage:
    python build.py          # validate data and write docs/index.html
    python build.py --check  # validate only
"""
import datetime as dt
import html
import json
import os
import sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
UK = ZoneInfo("Europe/London")
AMS = ZoneInfo("Europe/Amsterdam")

ROUNDS = ["R1", "R2", "R3", "R4", "QF", "SF", "F"]
SIZE = {"R1": 64, "R2": 32, "R3": 16, "R4": 8, "QF": 4, "SF": 2, "F": 1}
SETS_TO_WIN = {"R1": 3, "R2": 3, "R3": 4, "R4": 4, "QF": 5, "SF": 6, "F": 7}
NAME = {"R1": "Round 1", "R2": "Round 2", "R3": "Round 3", "R4": "Round 4",
        "QF": "Quarter-final", "SF": "Semi-final", "F": "Final"}
NAMES = {"QF": "Quarter-finals", "SF": "Semi-finals", "F": "Final"}


def load(name):
    with open(os.path.join(ROOT, "data", name), encoding="utf-8") as f:
        return json.load(f)


def rnd(mid):
    return mid.split("-")[0]


def num(mid):
    return int(mid.split("-")[1])


def feeders(mid):
    r, k = rnd(mid), num(mid)
    prev = ROUNDS[ROUNDS.index(r) - 1]
    return f"{prev}-{2 * k - 1}", f"{prev}-{2 * k}"


class Bracket:
    def __init__(self, draw, results):
        self.r1 = {m["id"]: m["players"] for m in draw["round1"]}
        self.results = results
        self.errors = []
        self._winner = {}
        for r in ROUNDS:
            for k in range(1, SIZE[r] + 1):
                self._decide(f"{r}-{k}")
        for mid in results:
            if rnd(mid) not in SIZE or not (1 <= num(mid) <= SIZE[rnd(mid)]):
                self.errors.append(f"results.json: unknown match id {mid}")

    def sides(self, mid):
        """List of two lists: the possible players on each side."""
        if rnd(mid) == "R1":
            return [[p] for p in self.r1[mid]]
        return [self.possible(f) for f in feeders(mid)]

    def possible(self, mid):
        w = self._winner.get(mid)
        if w:
            return [w]
        a, b = self.sides(mid)
        return a + b

    def winner(self, mid):
        return self._winner.get(mid)

    def score(self, mid):
        """(sets of side 1, sets of side 2) or None; None also for a walkover."""
        res = self.results.get(mid)
        if not res or res.startswith("w/o"):
            return None
        a, b = res.split("-")
        return int(a), int(b)

    def _decide(self, mid):
        res = self.results.get(mid)
        if not res:
            return
        a, b = self.sides(mid)
        if len(a) != 1 or len(b) != 1:
            self.errors.append(f"{mid}: result {res!r} entered but the players are not known yet")
            return
        a, b = a[0], b[0]
        if res.startswith("w/o:"):
            w = res[4:].strip()
            if w not in (a, b):
                self.errors.append(f"{mid}: walkover winner {w!r} is not {a!r} or {b!r}")
                return
            self._winner[mid] = w
            return
        try:
            x, y = (int(v) for v in res.split("-"))
        except ValueError:
            self.errors.append(f"{mid}: score {res!r} is not like '3-1'")
            return
        need = SETS_TO_WIN[rnd(mid)]
        if sorted((x, y))[1] != need or x == y:
            self.errors.append(f"{mid}: score {res!r} — the winner needs exactly {need} sets")
            return
        self._winner[mid] = a if x > y else b


def check_schedule(sched):
    errors, seen = [], {}
    for s in sched["sessions"]:
        where = f"{s['date']} {s['session']}"
        if s["matches"]:
            got = {}
            for m in s["matches"]:
                if m in seen:
                    errors.append(f"{m} is in two sessions: {seen[m]} and {where}")
                seen[m] = where
                got[rnd(m)] = got.get(rnd(m), 0) + 1
            # Mixed sessions may list only their complete earlier round(s) so far.
            order = sorted(s["rounds"], key=ROUNDS.index)
            allowed = [{r: s["rounds"][r] for r in order[:i]} for i in range(1, len(order) + 1)]
            if got not in allowed:
                errors.append(f"{where}: matches {s['matches']} do not fit rounds {s['rounds']}")
    return errors


def infer_earlier_rounds(sched):
    """Fill in the earlier round(s) of mixed sessions where the ties are certain.

    A round's ties are certain when this is the only session still missing ties
    of that round, and exactly as many ties are left as the session needs. The
    last round of a session is never filled in: its order has to be announced.
    """
    def missing(s, r):
        return s["rounds"].get(r, 0) - sum(rnd(m) == r for m in s["matches"])

    for s in sched["sessions"]:
        for r in sorted(s["rounds"], key=ROUNDS.index)[:-1]:
            need = missing(s, r)
            if not need:
                continue
            placed = {m for t in sched["sessions"] for m in t["matches"]}
            left = [f"{r}-{k}" for k in range(1, SIZE[r] + 1) if f"{r}-{k}" not in placed]
            if len(left) != need or any(missing(t, r) for t in sched["sessions"] if t is not s):
                break
            s["matches"] = s["matches"] + left


def side_label(players):
    if len(players) <= 2:
        return "/".join(players)
    return "TBD"


def match_html(b, mid, seeds):
    a, c = b.sides(mid)
    w = b.winner(mid)
    sc = b.score(mid)

    def side(ps):
        lab = html.escape(side_label(ps))
        if len(ps) == 1 and ps[0] in seeds and rnd(mid) in ("R1", "R2"):
            lab += f' <span class=seed>({seeds[ps[0]]})</span>'
        if w and ps == [w]:
            return f"<b>{lab}</b>"
        if w:
            return f'<span class=lost>{lab}</span>'
        return lab

    mid_txt = f"{sc[0]}-{sc[1]}" if sc else ("w/o" if w else "–")
    cls = "m done" if w else "m"
    return (f'<li class="{cls}"><span class=p1>{side(a)}</span>'
            f'<span class=sc>{mid_txt}</span><span class=p2>{side(c)}</span></li>')


def ams_time(date, hhmm):
    t = dt.datetime.fromisoformat(f"{date}T{hhmm}").replace(tzinfo=UK).astimezone(AMS)
    return f"{t:%H:%M}"


def day_label(date):
    d = dt.date.fromisoformat(date)
    return f"{d:%a} {d.day} {d:%b}"


def rounds_label(rounds):
    parts = []
    for r, n in rounds.items():
        name = NAMES.get(r) if n > 1 else NAME[r]
        name = name or NAME[r]
        parts.append(f"{n} × {name}" if len(rounds) > 1 else name)
    return " + ".join(parts)


def session_html(b, s, seeds):
    when = "Afternoon" if s["session"] == "afternoon" else "Evening"
    head = (f'<h3>{when} <span class=t>{ams_time(s["date"], s["start_uk"])}</span>'
            f' <span class=r>{html.escape(rounds_label(s["rounds"]))}</span></h3>')
    body = ""
    if s["matches"]:
        body = "<ul>" + "".join(match_html(b, m, seeds) for m in s["matches"]) + "</ul>"
    listed = {rnd(m) for m in s["matches"]}
    rest = {r: n for r, n in s["rounds"].items() if r not in listed}
    if rest:
        n = sum(rest.values())
        what = f"{n} {'match' if n == 1 else 'matches'}"
        if listed:
            what = " + ".join(f"{k} × {NAME[r]}" for r, k in rest.items())
        body += f'<p class=tba>{what} · order of play not announced yet</p>'
    start = dt.datetime.fromisoformat(f"{s['date']}T{s['start_uk']}").replace(tzinfo=UK)
    done = not rest and all(b.winner(m) for m in s["matches"])
    return (f'<div class=sess data-start="{start.astimezone(dt.timezone.utc):%Y-%m-%dT%H:%MZ}"'
            f' data-done="{int(done)}">{head}{body}</div>')


def build(now=None):
    draw, sched, res = load("draw.json"), load("schedule.json"), load("results.json")
    b = Bracket(draw, res["results"])
    errors = b.errors + check_schedule(sched)
    if errors:
        return None, errors
    infer_earlier_rounds(sched)
    placed_all = {m for s in sched["sessions"] for m in s["matches"]}
    for mid in res["results"]:
        if mid not in placed_all:
            print(f"warning: {mid} has a result but is not in any session in schedule.json", file=sys.stderr)
    seeds = draw["seeds"]
    now = now or dt.datetime.now(AMS)

    days = {}
    for s in sched["sessions"]:
        days.setdefault(s["date"], []).append(s)

    def day_html(d):
        return (f'<section class=day><h2>{day_label(d)}</h2>'
                + "".join(session_html(b, s, seeds) for s in days[d]) + "</section>")

    # Ties not yet given a session: list them per round once every side is down
    # to at most two players.
    placed = {m for s in sched["sessions"] for m in s["matches"]}
    pending = []
    for r in ROUNDS[1:]:
        ties = [f"{r}-{k}" for k in range(1, SIZE[r] + 1)]
        open_ties = [t for t in ties if t not in placed and not b.winner(t)]
        shown = [t for t in open_ties if all(len(x) <= 2 for x in b.sides(t))]
        if not shown:
            continue
        dates = sorted(s["date"] for s in sched["sessions"] if r in s["rounds"])
        span = f"{day_label(dates[0])} – {day_label(dates[-1])}" if dates else ""
        pending.append(
            f'<section class=pend><h2>{NAMES.get(r, NAME[r]) if r in NAMES else NAME[r]}'
            f' <span class=r>{span}</span></h2>'
            f'<p class=tba>Order of play not announced yet. Ties in draw order:</p>'
            "<ul>" + "".join(match_html(b, t, seeds) for t in shown) + "</ul></section>")

    champion = b.winner("F-1")
    updated = f"{now:%a} {now.day} {now:%b} {now:%H:%M}"
    page = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'>
<title>{html.escape(draw['title'])}</title><style>
:root{{--bg:#fbfaf7;--fg:#1d1b18;--mut:#6d675e;--line:#e4e0d8;--acc:#1f6b3a}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161513;--fg:#ece8e1;--mut:#a39d93;--line:#2c2a26;--acc:#6fcf8f}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:640px;margin:0 auto;padding:26px 16px 60px}}
h1{{font-size:1.45rem;margin:0 0 2px}}
.sub{{color:var(--mut);margin:0 0 22px;font-size:.9rem}}
.champ{{font-size:1.1rem;margin:0 0 22px;color:var(--acc)}}
h2{{font-size:1.1rem;margin:0 0 6px;padding-bottom:4px;border-bottom:1px solid var(--line)}}
h3{{font-size:.85rem;font-weight:600;margin:10px 0 4px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}}
h3 .t{{color:var(--fg)}} .r{{font-weight:400;color:var(--mut);text-transform:none;letter-spacing:0;font-size:.85rem}}
section{{margin:0 0 24px}}
ul{{list-style:none;margin:0;padding:0}}
li.m{{display:grid;grid-template-columns:1fr 3.2em 1fr;gap:6px;padding:3px 0}}
.p1{{text-align:right}} .sc{{text-align:center;color:var(--mut);font-variant-numeric:tabular-nums}}
li.done .sc{{color:var(--fg);font-weight:600}}
.lost{{color:var(--mut)}} .seed{{color:var(--mut);font-size:.8em}}
.tba{{color:var(--mut);font-size:.9rem;margin:2px 0 8px}}
[hidden]{{display:none!important}}
nav.filters{{margin:0 0 20px}}
nav.filters button{{font:inherit;font-size:.9rem;border:1px solid var(--line);background:transparent;color:var(--fg);border-radius:999px;padding:4px 14px;cursor:pointer}}
nav.filters button::before{{content:'○ '}}
nav.filters button[aria-pressed=true]{{background:var(--fg);color:var(--bg);border-color:var(--fg)}}
nav.filters button[aria-pressed=true]::before{{content:'✓ '}}
.sess.past h3{{opacity:.6}}
</style></head><body><main>
<h1>{html.escape(draw['title'])}</h1>
<p class=sub>Alexandra Palace · times are Amsterdam time · updated {updated}</p>
{f'<p class=champ>🏆 {html.escape(champion)} is world champion</p>' if champion else ''}
<nav class=filters><button id=upcoming aria-pressed=true>Upcoming only</button></nav>
<p id=none class=tba hidden>No more matches: the tournament is over. Switch off the filter to see all results.</p>
{''.join(day_html(d) for d in sorted(days))}
{''.join(pending)}
</main><script>
(function(){{
  var btn=document.getElementById('upcoming'), KEY='darts-upcoming', on=true;
  try{{ if(localStorage.getItem(KEY)==='0') on=false; }}catch(e){{}}
  // A session counts as played once all its results are in, or 4.5 hours after it started.
  function apply(){{
    var now=Date.now(), left=0;
    btn.setAttribute('aria-pressed', on);
    document.querySelectorAll('section.day').forEach(function(day){{
      var shown=0;
      day.querySelectorAll('.sess').forEach(function(s){{
        var past=s.dataset.done==='1' || now>Date.parse(s.dataset.start)+4.5*3600e3;
        s.classList.toggle('past', past);
        s.hidden=on && past;
        if(!s.hidden) shown++;
        if(!past) left++;
      }});
      day.hidden=!shown;
    }});
    document.getElementById('none').hidden=!(on && !left);
  }}
  btn.addEventListener('click', function(){{
    on=!on;
    try{{ localStorage.setItem(KEY, on?'1':'0'); }}catch(e){{}}
    apply();
  }});
  apply();
}})();
</script></body></html>
"""
    return page, []


def main():
    page, errors = build()
    if errors:
        print("Data errors:", *errors, sep="\n  ")
        sys.exit(1)
    if "--check" in sys.argv:
        print("Data OK")
        return
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("Wrote docs/index.html")


if __name__ == "__main__":
    main()
