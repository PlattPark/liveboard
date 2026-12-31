#!/usr/bin/env python3
"""Checks for computa.py that need no Slack, GitHub or Square:  python3 tools/computa_test.py

Each block is a thing that went wrong on the wall or in the bot in Nov 2026 and the behaviour that replaced it.
Nothing here touches the network; git checks run in throwaway folders."""
import os, sys, json, copy, shutil, tempfile, subprocess, importlib.util
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for k in ("SLACK_BOT_TOKEN", "GITHUB_TOKEN", "ANTHROPIC_API_KEY", "SQUARE_ACCESS_TOKEN", "SPOTHOPPER_EMAIL",
          "SPOTHOPPER_PASSWORD", "GITHUB_ACTIONS", "COMPUTA_CAUGHT_UP"):
    os.environ.pop(k, None)
os.environ["COMPUTA_TIMERS"] = os.path.join(tempfile.mkdtemp(prefix="computa_t_"), "timers.json")

def load():
    spec = importlib.util.spec_from_file_location("computa_under_test", os.path.join(ROOT, "computa.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.slack = lambda *a, **k: {"ok": True}
    m.gh = lambda *a, **k: None
    m.square = None
    m.spothopper = None
    return m

c = load()
PASS, FAIL = [0], []
def check(name, got, want=True):
    if got == want: PASS[0] += 1
    else: FAIL.append("%s\n      got  %r\n      want %r" % (name, got, want))

def wall():
    """A wall like the one on Nov 18 2026."""
    def b(name, price, p10, vessel="tank10", oz=20000, **kw):
        d = {"id": c.norm(name), "name": name, "price": price, "price10": p10, "color": "#ccaa44", "vessel": vessel,
             "vesselLabel": {"tank10": "10 BBL", "tank20": "20 BBL", "keg-half": "1/2 BBL"}[vessel], "remainingOz": oz,
             "abv": 5.0, "style": "Ale", "levelAt": "2026-10-19T18:10:29.035Z"}
        d.update(kw); return d
    return [b("Platty Lite", 6.5, 4.75, "tank20", 10316), b("Astronaut Amber", 7.5, 5.5), b("Nutorious", 8.5, 6.25),
            b("Madagascar Dream", 8.0, 6.0, "tank20", 25792), b("Grandma's Pumpkin Pie", 8.0, 6.0), b("Witbier", 7.5, 5.5),
            b("Tropical Snow Dance", 8.5, 6.25), b("Nadare", 7.5, 5.5, "keg-half", 1091, sash="last keg"),
            b("Phaded", 7.5, 5.5), b("Half Acre Waybird", 8.5, 5.25, "keg-half", 1984, guest=True, sash="guest tap"),
            b("Plattmosphere", 8.5, 6.25, "tank20", 7936)]

# ---- 1. levels as people type them -------------------------------------------------------------------------------
def lvl(text, vessel="tank20"):
    beer = {"name": "Plattmosphere", "vessel": vessel, "vesselLabel": "20 BBL", "remainingOz": 1}
    out = c.read_level(text, beer)
    return beer["remainingOz"], beer["vessel"], beer["vesselLabel"], out

check("1/2bbl in a 1/2bbl is a full half-barrel keg", lvl("Plattmo is back on, 1/2bbl in a 1/2bbl")[:3], (1984, "keg-half", "1/2 BBL"))
check("1/2 bbl in a 1/2 bbl (spaces)", lvl("plattmo is back on, 1/2 bbl in a 1/2 bbl")[:3], (1984, "keg-half", "1/2 BBL"))
check("half barrel", lvl("waybird is back on, half barrel")[:3], (1984, "keg-half", "1/2 BBL"))
check(".5bbl is half a barrel, not five", lvl("nadare is back on, .5bbl")[:3], (1984, "keg-half", "1/2 BBL"))
check("0.5bbl", lvl("nadare is back on, 0.5bbl")[:3], (1984, "keg-half", "1/2 BBL"))
check("sixtel", lvl("x is back on, 1/6bbl")[:2], (661, "keg-half"))
check("6bbl in a 10bbl", lvl("chela is back on, 6bbl in a 10bbl")[:3], (23808, "tank10", "10 BBL"))
check("9.3bbl in a 10bbl tank", lvl("9.3bbl in a 10bbl tank")[:3], (36902, "tank10", "10 BBL"))
check("12 bbl in a 20 bbl", lvl("platty lite is back on, 12 bbl in a 20 bbl", "tank10")[:3], (47616, "tank20", "20 BBL"))
check("18bbl with no size keeps the 20", lvl("plattmo is back on, 18bbl")[:3], (71424, "tank20", "20 BBL"))
check("more than the vessel holds is capped", lvl("x is back on, 12bbl in a 10bbl")[:3], (39680, "tank10", "10 BBL"))
check("an odd size keeps the vessel", lvl("x is back on, 2bbl in a 15bbl")[:3], (7936, "tank20", "20 BBL"))
check("no level in the message changes nothing", lvl("plattmo is back on"), (1, "tank20", "20 BBL", ""))
r = lvl("plattmo is back on, 18bbl", "keg-half")
check("18bbl said about a keg beer: it is in the 20 now", r[:3], (71424, "tank20", "20 BBL"))
r = lvl("plattmo is back on, 7bbl", "keg-half")
check("7bbl said about a keg beer: drawn as a 10, and it says so", (r[1], "in a 20bbl" in r[3]), ("tank10", True))
check("a price is not a level", c.LEVEL_RE.search("waybird 10oz is now $6.25") is None)
check("barrel-aged is not a level", c.LEVEL_RE.search("New beer: Oak Stout, bourbon barrel aged, 9%") is None)

# ---- 2. the 10oz price follows the wall ---------------------------------------------------------------------------
w = wall(); way = next(b for b in w if b["name"] == "Half Acre Waybird")
check("an $8.50 pint is a $6.25 10oz today", c.ten_oz_for(way, w), 6.25)
check("a pint price nobody else has falls back to the ladder", c.ten_oz_for({"price": 9.0}, w), 6.5)
check("a pint price off the ladder gives nothing", c.ten_oz_for({"price": 7.0}, w), None)
note = c.refresh_ten_oz(way, w)
check("coming back moves a stale 10oz onto the ladder", (way["price10"], ":moneybag:" in note, "$5.25" in note), (6.25, True, True))
check("and leaves a current one alone", c.refresh_ten_oz(next(b for b in w if b["name"] == "Nutorious"), w), "")

# ---- 3. "back on" end to end: price, level, and the reply is shown --------------------------------------------------
data = {"beers": [b for b in wall() if b["name"] not in ("Plattmosphere",)],
        "recent": [dict(next(b for b in wall() if b["name"] == "Plattmosphere"), price10=5.25, offSince="2026-11-10")]}
msg = {"ts": "1.0", "text": "Plattmo is back on, 1/2bbl in a 1/2bbl"}
change, rep = c.handle_one(msg, data, [], "C1", "back", "Plattmo", msg["text"])
pm = next(b for b in data["beers"] if b["name"] == "Plattmosphere")
check("Plattmosphere back on a keg: vessel, level, 10oz", (pm["vessel"], pm["remainingOz"], pm["price10"]), ("keg-half", 1984, 6.25))
check("the change line names the price", "10oz $6.25" in change)
check("the price note is on its own line so it is posted, not swallowed by a tick", "\n:moneybag:" in rep[2])

# a keg beer that kicked and comes back with no level given is a new, full keg, and is no longer on its "last keg"
old_keg = dict(next(b for b in wall() if b["name"] == "Nadare"), offSince="2026-11-12")      # 1091 oz, sash "last keg", levelAt Oct 19
data = {"beers": [b for b in wall() if b["name"] != "Nadare"], "recent": [old_keg]}
c.handle_one({"ts": "1.5", "text": "nadare is back on"}, data, [], "C1", "back", "nadare", "nadare is back on")
nd = next(b for b in data["beers"] if b["name"] == "Nadare")
check("a keg beer back on with no level: a full keg, measured now, last-keg sash gone",
      (nd["remainingOz"], nd.get("sash"), nd["levelAt"] > "2026-11-18"), (1984, None, True))
old_tank = dict(next(b for b in wall() if b["name"] == "Witbier"), offSince="2026-11-12")
data = {"beers": [b for b in wall() if b["name"] != "Witbier"], "recent": [old_tank]}
c.handle_one({"ts": "1.6", "text": "witbier is back on"}, data, [], "C1", "back", "witbier", "witbier is back on")
wt = next(b for b in data["beers"] if b["name"] == "Witbier")
check("a tank beer back on with no level keeps its number until someone measures it", (wt["remainingOz"], wt["levelAt"]), (20000, "2026-10-19T18:10:29.035Z"))
data = {"beers": wall(), "recent": []}
c.handle_one({"ts": "1.7", "text": "phaded is on last keg"}, data, [], "C1", "lastkeg", "phaded", None)
ph = next(b for b in data["beers"] if b["name"] == "Phaded")
check("'last keg' counts as a measurement, so an older sheet reading can't redraw it as a tank",
      (ph["vessel"], ph["sash"], ph["levelAt"] > "2026-11-18"), ("keg-half", "last keg", True))
stale = {"sheet": "November 26", "tab": "wk5", "updated": "2026-11-16T19:58:54.111Z", "levels": [{"name": "Phaded", "sv": "5", "bbls": 8}]}
changes, summary = c.cellar_apply(stale, data, {})
check("...which is what happened to Nadare on Nov 18", (ph["vessel"], changes), ("keg-half", []))

data = {"beers": wall(), "recent": []}
change, rep = c.handle_one({"ts": "2.0", "text": "86 nadare"}, data, [], "C1", "remove", "nadare", None)
check("an 86 says where it lands without promising the website", ("website" in rep[2], "the board and the menu" in rep[2]), (False, True))
class _Site:
    @staticmethod
    def enabled(): return True
c.spothopper = _Site
check("...and names the website when its sync is on", c.reaches(), "the board, the menu and the website")
c.spothopper = None

# ---- 4. a new beer: style casing and the ladder ---------------------------------------------------------------------
data = {"beers": wall(), "recent": []}
out = c.handle({"ts": "3.0", "text": "New beer: Test Haze — hazy ipa, 6.5%, juicy · guest tap"}, data, [], "C0AQ68G7DRB")
nb = next((b for b in data["beers"] if b["name"] == "Test Haze"), None)
check("a new beer goes up", nb is not None)
if nb:
    check("style is 'Hazy IPA', never 'Hazy Ipa'", nb["style"], "Hazy IPA")
    check("its 10oz comes off the ladder for its pint price", nb["price10"], c.ten_oz_for(nb, data["beers"]))
    check("the reply shows the 10oz so someone can correct it", "10oz $" in (out[1][2] if out and out[1] else ""))
import newbeer
check("style_case keeps acronyms", [newbeer.style_case(s) for s in ("hazy ipa", "West Coast IPA", "ddh neipa", "märzen", "Pale Ale")],
      ["Hazy IPA", "West Coast IPA", "DDH NEIPA", "Märzen", "Pale Ale"])

# ---- 5. register names -> whose tank, how many ounces -----------------------------------------------------------------
w = wall()
POS = {
    "\U0001F948 Platty Lite Pint": ("Platty Lite", 16, "pint"), "\U0001F948 Platty Lite 10oz": ("Platty Lite", 10, "10oz"),
    "\U0001F948 Platty Lite Crowler": ("Platty Lite", 32, "crowler"), "\U0001F948 Wednesday Platty Lite Pitcher": ("Platty Lite", 32, "pitcher"),
    "Phaded": ("Phaded", 16, "pint"), "Phaded (10 oz)": ("Phaded", 10, "10oz"), "Phaded Crowler": ("Phaded", 32, "crowler"),
    "Witbier": ("Witbier", 16, "pint"), "Witbier 10oz.": ("Witbier", 10, "10oz"),
    "\U0001F947 Pistachio Cream Ale": ("Nutorious", 16, "pint"), "\U0001F947 Pistachio Cream (10oz)": ("Nutorious", 10, "10oz"),
    "\U0001F947 Pistachio Cream Ale (Crowler)": ("Nutorious", 32, "crowler"), "Pistachio Taster": ("Nutorious", 4, "taster"),
    "\U0001F947 Pistachio 4-Pack": None,
    "Madagascar Dream Cream Ale NITRO Pint": ("Madagascar Dream", 16, "pint"), "Madagascar Dream 10oz.": ("Madagascar Dream", 10, "10oz"),
    "Madagascar Taster": ("Madagascar Dream", 4, "taster"),
    "Grandma's Pumpkin Pie Pumpkin Ale NITRO Pint": ("Grandma's Pumpkin Pie", 16, "pint"), "Nitro Pumpkin Pint\U0001F383": ("Grandma's Pumpkin Pie", 16, "pint"),
    "Grandma's Pumpkin Pie 10oz.": ("Grandma's Pumpkin Pie", 10, "10oz"), "Pumpkin 10 Oz \U0001F383": ("Grandma's Pumpkin Pie", 10, "10oz"),
    "Pumpkin taster \U0001F383": ("Grandma's Pumpkin Pie", 4, "taster"),
    "Tropical Snow Dance Pint": ("Tropical Snow Dance", 16, "pint"), "Tropical Snow Dance 10oz": ("Tropical Snow Dance", 10, "10oz"),
    "Tropical Taster": ("Tropical Snow Dance", 4, "taster"), "Tropical Snowdance IPA - 4 Pack": None,
    "Nadare Pint": ("Nadare", 16, "pint"), "Nadare 10oz": ("Nadare", 10, "10oz"), "Nadare Crowler": ("Nadare", 32, "crowler"),
    "Astronaut Amber Pint": ("Astronaut Amber", 16, "pint"), "Astronaut Amber 10oz": ("Astronaut Amber", 10, "10oz"),
    "Astronaut Amber Ale Crowler": ("Astronaut Amber", 32, "crowler"), "Astronaut Taster": ("Astronaut Amber", 4, "taster"),
    "Astro Amber (4pk)": None,
    "\U0001F948 Plattmosphere Pint": ("Plattmosphere", 16, "pint"), "\U0001F948 Plattmosphere (10oz)": ("Plattmosphere", 10, "10oz"),
    "\U0001F948 Plattmosphere Crowler": ("Plattmosphere", 32, "crowler"), "\U0001F948 Plattmosphere Taster": ("Plattmosphere", 4, "taster"),
    "\U0001F948 Plattmosphere 4pk": None,
    "GUEST Verboten Stealth Haze 16oz.": ("Half Acre Waybird", 16, "pint"), "GUEST Verboten Stealth Haze 10oz.": ("Half Acre Waybird", 10, "10oz"),
    "GUEST Half Acre Waybird 16oz.": ("Half Acre Waybird", 16, "pint"),
    "Wednesday Special Pitcher": (None, 32, "pitcher"), "Pitcher (32 oz)": (None, 32, "pitcher"),
    "Taster Paddle": None, "Chela Pint": None, "Chela Morena 4pk": None, "Pacific Detour Pint": None, "Mango Wheat Taster": None,
    "Turkey": None, "Red Wine": None, "Draft Cocktail": None, "Pint & Glass": None, "Fountain Soda": None, "Hard Kombucha": None,
    "Keg Deposit": None, "N/A Beer": None, "Dry Cider": None, "Italian Job": None, "Pumpkin Bread": None, "Pistachio Muffin": None,
    "$12 Burrito and Crowler \U0001F32F": None, "Build Your Own Case": None, "Witbier Keg": None, "": None,
}
for name, want in POS.items():
    check("register line %r" % name, c.pos_line(name, w), want)
check("every beer on the wall has at least one register name that reaches it",
      sorted(set(v[0] for v in POS.values() if v and v[0])), sorted(b["name"] for b in w))

# ---- 6. the sales ledger: rebuilt from the register, never restarted at zero -----------------------------------------
T0 = datetime(2026, 11, 18, 20, 0, 0, tzinfo=timezone.utc)
clock = {"t": T0}
class FakeDT(datetime):
    @classmethod
    def now(cls, tz=None): return clock["t"].astimezone(tz) if tz else clock["t"].replace(tzinfo=None)
class FakeTime:
    @staticmethod
    def time(): return clock["t"].timestamp()
    @staticmethod
    def sleep(x): pass
orders = []
def order(when, *lines):
    orders.append({"closed_at": when.isoformat().replace("+00:00", "Z"), "line_items": [{"name": n, "quantity": str(q)} for n, q in lines]})
class Sq:
    LOCATION = "L"
    calls = 0
    def enabled(self): return True
    def search(self, q): return []
    def sold_out_state(self, o): return False
    def call(self, path, method="GET", body=None):
        Sq.calls += 1
        f = body["query"]["filter"]["date_time_filter"]["closed_at"]
        a, b = c._iso(f["start_at"]), c._iso(f["end_at"])
        return {"orders": [o for o in orders if a <= c._iso(o["closed_at"]) < b]}
c.datetime, c.time, c.square, c.DRY = FakeDT, FakeTime, Sq(), False
c._mt_now = lambda: clock["t"] - timedelta(hours=7)
w = wall()
for b in w: b["levelAt"] = "2026-11-16T19:58:54.111Z"            # Greg's Monday sheet
data = {"beers": w, "recent": []}
order(datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc), ("Phaded", 3))                                   # before the count: not counted
order(datetime(2026, 11, 17, 1, 0, tzinfo=timezone.utc), ("Phaded", 2), ("\U0001F947 Pistachio Cream Ale", 1), ("Turkey", 1))
order(datetime(2026, 11, 18, 2, 0, tzinfo=timezone.utc), ("GUEST Verboten Stealth Haze 16oz.", 4), ("Witbier 10oz.", 1), ("Wednesday Special Pitcher", 1))
state = {"shadow": {}}                                              # a lost ledger: no cursor, nothing counted
c.shadow_sales(state, data)
led = state["shadow"]["ledger"]
check("a lost ledger is rebuilt from the register back to each tank's measurement",
      (led["Phaded"]["oz"], led["Nutorious"]["oz"], led["Half Acre Waybird"]["oz"], led["Witbier"]["oz"]), (32, 16, 64, 10))
check("pours rung before the measurement are not counted", led["Phaded"]["pints"], 2)
clock["t"] = T0 + timedelta(minutes=40); open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
order(T0 + timedelta(minutes=10), ("Phaded", 1), ("Pitcher (32 oz)", 2))
c.shadow_sales(state, data)
check("then it counts forward from where it stopped", (state["shadow"]["ledger"]["Phaded"]["oz"], state["shadow"]["pitcher_oz"]), (48, 64))
# Greg re-measures one tank; the sheet is read two hours after he saved it
clock["t"] = T0 + timedelta(hours=6); open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
order(T0 + timedelta(hours=3, minutes=30), ("Phaded", 5))
order(T0 + timedelta(hours=4, minutes=30), ("Phaded", 2))
state["shadow"]["orders_since"] = (T0 + timedelta(hours=5)).isoformat()      # the cursor is already past both orders
next(b for b in w if b["name"] == "Phaded")["levelAt"] = (T0 + timedelta(hours=4)).isoformat()
c.shadow_sales(state, data)
check("a tank measured in the past starts from what sold since that measurement, not from zero",
      (state["shadow"]["ledger"]["Phaded"]["oz"], state["shadow"]["ledger"]["Phaded"]["base"] == (T0 + timedelta(hours=4)).isoformat()), (32, True))
check("the other tanks keep their count through that", state["shadow"]["ledger"]["Half Acre Waybird"]["oz"], 64)
# A ledger kept by the old register matching: Plattmosphere's base still matches its level, so nothing would restart
# its count - and the old matching never counted "🥈 Plattmosphere Pint". The version stamp rebuilds it, once.
clock["t"] = T0 + timedelta(hours=7); open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
next(b for b in w if b["name"] == "Plattmosphere")["levelAt"] = (T0 + timedelta(hours=1)).isoformat()
order(T0 + timedelta(minutes=50), ("\U0001F948 Plattmosphere Pint", 9))                                   # before its level: not counted
order(T0 + timedelta(hours=2), ("\U0001F948 Plattmosphere Pint", 3), ("\U0001F948 Plattmosphere (10oz)", 1))
old = {"shadow": {"orders_since": (T0 + timedelta(hours=6, minutes=30)).isoformat(), "pitcher_oz": 64,
                  "ledger": {b["name"]: {"base": b.get("levelAt") or "", "oz": 0, "pints": 0} for b in w}}}
c.shadow_sales(old, data)
check("a count kept by the old register matching is rebuilt, though its base never changed",
      (old["shadow"]["ledger"]["Plattmosphere"]["oz"], old["shadow"]["ledger"]["Plattmosphere"]["pints"], old["shadow"].get("ledger_v")), (58, 3, c.LEDGER_V))
check("the rebuild reaches the other beers too, and keeps the pitchers already counted",
      (old["shadow"]["ledger"]["Half Acre Waybird"]["oz"], old["shadow"]["pitcher_oz"]), (64, 64))
clock["t"] = T0 + timedelta(hours=8); open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
order(T0 + timedelta(hours=7, minutes=30), ("\U0001F948 Plattmosphere Pint", 1))
c.shadow_sales(old, data)
check("it is rebuilt once: the next pass counts forward from there", old["shadow"]["ledger"]["Plattmosphere"]["oz"], 74)

# Kegs follow the register (Nov 19 2026). Tanks do not.
check("without the wall's file version in hand, nothing above ever wrote a keg", next(b for b in w if b["name"] == "Half Acre Waybird")["remainingOz"], 1984)
commits, posts = [], []
_commit, _slack = c.commit_beers, c.slack
c.commit_beers = lambda d, sha, msg: (commits.append((json.loads(json.dumps(d)), sha, msg)) or True)
c.slack = lambda method, **kw: (posts.append(kw.get("text", "")) or {"ok": True})
kw_ = wall()
for b in kw_: b["levelAt"] = T0.isoformat()
keg = next(b for b in kw_ if b["name"] == "Plattmosphere"); keg.update(vessel="keg-half", vesselLabel="1/2 BBL", remainingOz=1984)
last = next(b for b in kw_ if b["name"] == "Nadare"); last["remainingOz"] = 100
tank = next(b for b in kw_ if b["name"] == "Phaded")
kdata, ks = {"beers": kw_, "recent": []}, {"shadow": {}}
del orders[:]
clock["t"] = T0 + timedelta(hours=1); open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
order(T0 + timedelta(minutes=20), ("\U0001F948 Plattmosphere Pint", 5), ("Nadare Pint", 4), ("Phaded", 6))
c.shadow_sales(ks, kdata, "sha1")
now1 = (T0 + timedelta(hours=1)).isoformat()
check("a keg drops by what the register rang, and is dated to that pass", (keg["remainingOz"], keg["levelAt"]), (1984 - 80, now1))
check("its count restarts from there", ks["shadow"]["ledger"]["Plattmosphere"], {"base": now1, "oz": 0, "pints": 0})
check("a last keg stops at four pints - it is never drawn empty while it is on the wall", last["remainingOz"], 64)
check("a tank is left to Greg's count, and its sales are still tallied", (tank["remainingOz"], ks["shadow"]["ledger"]["Phaded"]["oz"]), (20000, 96))
check("one write carries every keg, against the file version that was read",
      (len(commits), commits[0][1], sorted(b["name"] for b in commits[0][0]["beers"] if b["levelAt"] == now1)), (1, "sha1", ["Nadare", "Plattmosphere"]))
clock["t"] = T0 + timedelta(hours=1, minutes=16)
order(T0 + timedelta(hours=1, minutes=5), ("\U0001F948 Plattmosphere Pint", 4))
c.shadow_sales(ks, kdata, "sha2")
check("kegs are written at most about twice an hour", (len(commits), keg["remainingOz"]), (1, 1904))
clock["t"] = T0 + timedelta(hours=1, minutes=32)
c.shadow_sales(ks, kdata, "sha2")
check("the next write carries what was rung in between", (len(commits), keg["remainingOz"]), (2, 1904 - 64))
clock["t"] = T0 + timedelta(hours=3); keg["remainingOz"] = 40
order(T0 + timedelta(hours=2), ("\U0001F948 Plattmosphere Pint", 5))
c.shadow_sales(ks, kdata, "sha3")
check("more rung than the keg held: a fresh keg is on, and the count carries into it", keg["remainingOz"], 40 - 80 + 1984)
check("#board is told which keg was assumed", (len(posts), "Plattmosphere" in (posts or [""])[0]), (1, True))
c.commit_beers = lambda d, sha, msg: False
clock["t"] = T0 + timedelta(hours=4)
order(T0 + timedelta(hours=3, minutes=30), ("\U0001F948 Plattmosphere Pint", 3))
c.shadow_sales(ks, kdata, "sha4")
check("if the write fails the wall does not move, and the count is kept for the next pass",
      (keg["remainingOz"], ks["shadow"]["ledger"]["Plattmosphere"]["oz"]), (1944, 48))
c.KEG_MODE = "off"; c.commit_beers = lambda d, sha, msg: (commits.append((d, sha, msg)) or True)
clock["t"] = T0 + timedelta(hours=5)
c.shadow_sales(ks, kdata, "sha5")
check("KEG_LEVELS=off leaves the kegs alone", (len(commits), keg["remainingOz"]), (3, 1944))
c.KEG_MODE, c.commit_beers, c.slack = "on", _commit, _slack
c.datetime, c.time = datetime, __import__("time")

# ---- 7. Greg's sheet ---------------------------------------------------------------------------------------------------
w = wall()
next(b for b in w if b["name"] == "Plattmosphere").update(vessel="keg-half", vesselLabel="1/2 BBL", remainingOz=1984, levelAt="2026-11-17T18:32:27+00:00")
data = {"beers": w}
reading = {"sheet": "November 26", "tab": "wk 2", "updated": "2026-11-16T19:58:54.111Z", "levels": [
    {"name": "Tropic", "sv": "8", "bbls": 7}, {"name": "Astronaut", "sv": "3", "bbls": 6.8}, {"name": "Wit", "sv": "1", "bbls": 3.6},
    {"name": "Phaded", "sv": "5", "bbls": 5.8}, {"name": "Chela", "sv": "", "bbls": ""}, {"name": "Platty Lite", "sv": "6", "bbls": 14.4},
    {"name": "Cream", "sv": "4", "bbls": 18.2}, {"name": "Pumpkin", "sv": "2", "bbls": 3.6}, {"name": "Nadare", "sv": "", "bbls": ""},
    {"name": "Pistachio", "sv": "7", "bbls": 1.3}, {"name": "Plattmo", "sv": "", "bbls": ""}, {"name": "", "sv": "", "bbls": ""}]}
st = {}
changes, summary = c.cellar_apply(reading, data, st)
bbl = lambda n: round(next(b for b in w if b["name"] == n)["remainingOz"] / 3968.0, 1)
check("the Nov 16 sheet lands on the eight tanks", [bbl(n) for n in ("Tropical Snow Dance", "Astronaut Amber", "Witbier", "Phaded", "Platty Lite", "Madagascar Dream", "Grandma's Pumpkin Pie", "Nutorious")],
      [7.0, 6.8, 3.6, 5.8, 14.4, 18.2, 3.6, 1.3])
check("eight changes, one summary line", (len(changes), len(summary)), (8, 1))
check("kegs are left alone", (bbl("Nadare"), bbl("Plattmosphere"), bbl("Half Acre Waybird")), (0.3, 0.5, 0.5))
check("the same reading is not applied twice", c.cellar_apply(reading, data, st), ([], []))
r2 = dict(reading, updated="2026-11-23T19:40:00.000Z", levels=[{"name": "Plattmo", "sv": "6", "bbls": 18}, {"name": "Nadare", "sv": "jbt", "bbls": 9},
                                                                  {"name": "Tropic", "sv": "8", "bbls": 12}, {"name": "Wit", "sv": "1", "bbls": 3.6}])
changes, summary = c.cellar_apply(r2, data, st)
pm = next(b for b in w if b["name"] == "Plattmosphere"); nd = next(b for b in w if b["name"] == "Nadare"); ts = next(b for b in w if b["name"] == "Tropical Snow Dance")
check("a keg beer the sheet puts in serving tank 6 becomes a 20 BBL tank", (pm["vessel"], pm["vesselLabel"], bbl("Plattmosphere")), ("tank20", "20 BBL", 18.0))
check("a keg beer sitting in the brite tank stays a keg", (nd["vessel"], bbl("Nadare")), ("keg-half", 0.3))
check("twelve barrels can't be in a 10: it becomes a 20", (ts["vessel"], bbl("Tropical Snow Dance")), ("tank20", 12.0))
check("the summary says what moved", "now drawn as a 20 BBL tank" in summary[0])
w2 = wall(); next(b for b in w2 if b["name"] == "Witbier")["levelAt"] = "2026-11-17T20:00:00+00:00"
changes, summary = c.cellar_apply(reading, {"beers": w2}, {})
check("a level typed in Slack after the sheet was saved wins", ("Witbier" in " ".join(changes), any("Kept the newer Slack number for Witbier" in s for s in summary)), (False, True))

# ---- 8. an unreadable state file falls back to the last good copy -------------------------------------------------------
def git(d, *a):
    return subprocess.run(("git",) + a, cwd=d, capture_output=True, text=True, env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                          GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
base = tempfile.mkdtemp(prefix="computa_git_")
origin, a_dir, b_dir = (os.path.join(base, n) for n in ("origin.git", "runner", "other"))
git(base, "init", "-q", "--bare", "-b", "main", origin)
git(base, "clone", "-q", origin, b_dir)
def put(d, name, obj):
    open(os.path.join(d, name), "w").write(obj if isinstance(obj, str) else json.dumps(obj, indent=1))
put(b_dir, "computa_state.json", {"last_ts": {"C": "100.0"}, "shadow": {"ledger": {"Phaded": {"oz": 16}}}})
put(b_dir, "computa_queue.json", []); put(b_dir, "beers.json", {"beers": []}); put(b_dir, "code.txt", "v1")
git(b_dir, "add", "-A"); git(b_dir, "commit", "-qm", "one"); git(b_dir, "push", "-q", "origin", "HEAD:main")
git(base, "clone", "-q", origin, a_dir)                                   # the runner checks out here... and waits in the queue
put(b_dir, "computa_state.json", {"last_ts": {"C": "200.0"}, "shadow": {"ledger": {"Phaded": {"oz": 160}}}})
put(b_dir, "code.txt", "v2")
git(b_dir, "add", "-A"); git(b_dir, "commit", "-qm", "two"); git(b_dir, "push", "-q", "origin", "HEAD:main")
here = os.getcwd(); os.chdir(a_dir)
try:
    put(a_dir, "computa_state.json", "<<<<<<< Updated upstream\n{\"last_ts\": {}}\n=======\n{}\n>>>>>>> Stashed changes\n")
    got = c.load_json("computa_state.json", None)
    check("merge markers in the state file: the committed copy is used", got and got["last_ts"]["C"], "100.0")
    check("and the file is rewritten clean", json.load(open("computa_state.json"))["last_ts"]["C"], "100.0")
    check("a file outside the repo still just defaults", c.load_json(os.path.join(base, "nope.json"), {"d": 1}), {"d": 1})

    # ---- 9. a queued run catches up before it reads anything -----------------------------------------------------------
    git(a_dir, "checkout", "-q", "--", "."); execd = []
    c.os.execv = lambda *a: execd.append(a)
    os.environ["GITHUB_ACTIONS"] = "true"
    c.catch_up()
    check("stale checkout, nothing of its own: fast-forwarded to main and restarted on the fresh code",
          (json.load(open("computa_state.json"))["last_ts"]["C"], open("code.txt").read(), len(execd)), ("200.0", "v2", 1))
    os.environ.pop("COMPUTA_CAUGHT_UP", None)
    # the run has state it never got to push, and main has moved again
    put(a_dir, "computa_state.json", {"last_ts": {"C": "250.0"}, "shadow": {"ledger": {"Phaded": {"oz": 176}}}})
    put(b_dir, "code.txt", "v3"); put(b_dir, "computa_state.json", {"last_ts": {"C": "210.0"}})
    git(b_dir, "add", "-A"); git(b_dir, "commit", "-qm", "three"); git(b_dir, "push", "-q", "origin", "HEAD:main")
    execd[:] = []; c.catch_up()
    check("unpushed state of its own is kept, everything else comes from main, no merge",
          (json.load(open("computa_state.json"))["last_ts"]["C"], open("code.txt").read(), "<<<<" in open("computa_state.json").read()), ("250.0", "v3", False))
    os.environ.pop("COMPUTA_CAUGHT_UP", None)
    # a pull that stopped half way through a rebase
    git(a_dir, "add", "-A"); git(a_dir, "commit", "-qm", "local state")
    put(b_dir, "computa_state.json", {"last_ts": {"C": "260.0"}}); git(b_dir, "add", "-A"); git(b_dir, "commit", "-qm", "four"); git(b_dir, "push", "-q", "origin", "HEAD:main")
    r = git(a_dir, "pull", "--rebase", "origin", "main")
    check("(the test did produce a stuck rebase)", os.path.isdir(".git/rebase-merge") or os.path.isdir(".git/rebase-apply"))
    execd[:] = []; c.catch_up()
    st = json.load(open("computa_state.json"))
    check("a half-finished rebase is backed out and the folder is usable again",
          (os.path.isdir(".git/rebase-merge") or os.path.isdir(".git/rebase-apply"), st["last_ts"]["C"], git(a_dir, "rev-list", "--count", "HEAD..origin/main").stdout.strip()),
          (False, "250.0", "0"))
    os.environ.pop("GITHUB_ACTIONS", None); os.environ.pop("COMPUTA_CAUGHT_UP", None)
    before = git(a_dir, "rev-parse", "HEAD").stdout
    put(b_dir, "code.txt", "v5"); git(b_dir, "add", "-A"); git(b_dir, "commit", "-qm", "five"); git(b_dir, "push", "-q", "origin", "HEAD:main")
    c.catch_up()
    check("off GitHub it never touches git", git(a_dir, "rev-parse", "HEAD").stdout, before)
finally:
    os.chdir(here); shutil.rmtree(base, ignore_errors=True)

# ---- 10. a message Computa already answered is not acted on again -------------------------------------------------------
me = "UBOT"
check("a tick from Computa marks it answered", c.already_answered({"reactions": [{"name": "white_check_mark", "users": ["UBOT"]}]}, me))
check("a reply from Computa marks it answered", c.already_answered({"reply_users": ["U1", "UBOT"]}, me))
check("someone else's reaction does not", c.already_answered({"reactions": [{"name": "eyes", "users": ["U1"]}]}, me), False)
check("no bot id known: nothing is skipped", c.already_answered({"reactions": [{"name": "x", "users": ["UBOT"]}]}, None), False)
work = tempfile.mkdtemp(prefix="computa_run_"); os.chdir(work)
try:
    json.dump({"last_ts": {cid: "100.000000" for cid in c.CHANNELS}, "started": "x"}, open(c.STATE_PATH, "w"))
    handled, commits = [], []
    def fake_slack(method, **k):
        if method == "auth.test": return {"ok": True, "user_id": "UBOT"}
        if method == "conversations.history" and k["channel"] == "C0B3E5GF6UR":
            return {"ok": True, "messages": [
                {"type": "message", "ts": "150.000000", "text": "86 nadare", "reactions": [{"name": "white_check_mark", "users": ["UBOT"]}]},
                {"type": "message", "ts": "160.000000", "text": "86 phaded"}]}
        if method == "conversations.history": return {"ok": True, "messages": []}
        if method == "reactions.add": return {"ok": True}
        return {"ok": True}
    open(os.environ["COMPUTA_TIMERS"], "w").write("{}")
    c.slack = fake_slack; c.square = None
    wd = {"beers": wall(), "recent": []}
    c.fetch_beers = lambda: (wd, "sha")
    c.commit_beers = lambda d, sha, m: commits.append(m) or True
    c.website_sync = lambda *a, **k: None
    c.health = lambda *a, **k: None
    c.run_once()
    names = [b["name"] for b in wd["beers"]]
    check("the replayed 86 is skipped, the new one is done", ("Nadare" in names, "Phaded" in names, commits), (True, False, ["86 Phaded"]))
    check("and its place in the channel still moves past both", json.load(open(c.STATE_PATH))["last_ts"]["C0B3E5GF6UR"], "160.000000")
finally:
    os.chdir(here); shutil.rmtree(work, ignore_errors=True)

# ---- 11. a beer answers to what the crew calls it ("aka" in beers.json) -------------------------------------------------
# Nov 20 2026: the wall says Platt Park Porter, the brewers say coffee porter. "86 coffee porter" found nothing.
def porter_wall():
    w = wall()
    w.append({"id": "platt-park-porter", "name": "Platt Park Porter", "price": 8.0, "price10": 6.0, "color": "#3d2317",
              "vessel": "tank10", "vesselLabel": "10 BBL", "remainingOz": 38886, "abv": 4.8, "style": "Coffee Porter",
              "aka": ["Coffee Porter"], "levelAt": "2026-11-20T18:38:23+00:00"})
    return w

def found(text, pool=None):
    return [b["name"] for b in c.match_beers(text, porter_wall() if pool is None else pool)]

check("the wall name finds it", found("platt park porter"), ["Platt Park Porter"])
check("the crew's name finds it", found("coffee porter"), ["Platt Park Porter"])
check("the crew's name inside a longer phrase", found("the coffee porter keg"), ["Platt Park Porter"])
check("porter alone still finds it", found("porter"), ["Platt Park Porter"])
check("Greg's sheet shorthand still finds it", found("PP Porter"), ["Platt Park Porter"])
check("half an aka is not a match", found("coffee"), [])
check("an aka changes nothing for the other beers", (found("witbier"), found("plattmo"), found("nadara")), (["Witbier"], ["Plattmosphere"], ["Nadare"]))
two = porter_wall(); two[0]["aka"] = ["Coffee Porter"]
check("two beers sharing an aka both come back", sorted(found("coffee porter", two)), ["Platt Park Porter", "Platty Lite"])
check("so nothing is guessed", c.match_beer("coffee porter", two), None)
junk = porter_wall(); junk[-1]["aka"] = "Coffee Porter"            # a string where a list belongs: ignored, not read letter by letter
check("a malformed aka is ignored", (found("coffee porter", junk), found("c", junk)), ([], []))
d11 = {"beers": porter_wall(), "recent": []}
out = c.handle({"ts": "11.0", "text": "86 coffee porter"}, d11, [], "C0AQ68G7DRB")
check("86 by the crew's name takes it off the wall", (out[0], [b["name"] for b in d11["beers"] if "Porter" in b["name"]], [b["name"] for b in d11["recent"]][:1]),
      ("86 Platt Park Porter", [], ["Platt Park Porter"]))
out = c.handle({"ts": "11.1", "text": "coffee porter is back on, 9.5bbl in a 10bbl"}, d11, [], "C0AQ68G7DRB")
check("and the crew's name brings it back with its level", (d11["beers"][-1]["name"], d11["beers"][-1]["remainingOz"], d11["beers"][-1].get("aka")),
      ("Platt Park Porter", int(9.5 * 3968), ["Coffee Porter"]))
sheet = {"beers": porter_wall(), "recent": []}
ch, _ = c.cellar_apply({"sheet": "November 26", "tab": "wk 4", "updated": "2026-11-23T20:00:00.000Z",
                        "levels": [{"name": "Coffee Porter", "bbls": 8.9, "sv": "2"}]}, sheet, {})
check("Greg's sheet can call it coffee porter too", (ch, sheet["beers"][-1]["remainingOz"]), (["Platt Park Porter level 8.9 (sheet)"], int(8.9 * 3968)))
# The register has four porter buttons and only the pint carries the wall's name. "pos" names the rest.
reg = porter_wall(); reg[-1]["pos"] = ["Porter"]
check("every porter button on the register pours from its tank",
      [c.pos_line(n, reg) for n in ("Platt Park Porter Pint", "Porter 10 Oz", "Porter Crowler\u2615\ufe0f", "Porter Taster \u2615\ufe0f")],
      [("Platt Park Porter", 16, "pint"), ("Platt Park Porter", 10, "10oz"), ("Platt Park Porter", 32, "crowler"), ("Platt Park Porter", 4, "taster")])
check("without it only the pint counted", [c.pos_line(n, porter_wall()) for n in ("Platt Park Porter Pint", "Porter 10 Oz")],
      [("Platt Park Porter", 16, "pint"), None])
check("and it claims nobody else's button", [c.pos_line(n, reg) for n in ("Collab Crowler", "Phaded", "Taster Paddle")], [None, ("Phaded", 16, "pint"), None])

# ---- 12. Hot Cocktails: one row on Also Pouring with four drinks under it (Dec 1 2026) ----------------------------------
# The row is a category like the others, so the crew's words have to land on the right thing: "86 honey butter rum" takes
# one drink off, "hot drinks" means the row, and "cider" still means the cider - not the hot Aperol one.
def side():
    return [{"name": "Hot Cocktails", "sub": "Hot Honey Toddy \u00b7 Honey Butter Rum \u00b7 Hot Aperol Cider \u00b7 Mexican Hot Chocolate", "price": "$11\u201312"},
            {"name": "Dry Cider", "sub": "2 Towns", "price": "$9"}, {"name": "Seasonal Cider", "sub": "apple orange cranberry", "price": "$9"},
            {"name": "Frozen Drinks", "sub": "Mexican Firing Squad", "price": "$12"}]

def flavor(text):
    row, fl = c.match_flavor(text, side())
    return (row["name"], fl) if row else None

check("the row answers to its name", (c.match_also("hot cocktails", side()) or {}).get("name"), "Hot Cocktails")
check("and to what the crew will call it", [(c.match_also(w, side()) or {}).get("name") for w in ("hot drinks", "hot cocktail", "the hot cocktails")],
      ["Hot Cocktails"] * 3)
check("cider is still the cider row", (c.match_also("cider", side()) or {}).get("name"), "Dry Cider")
check("frozen is still the frozen row", (c.match_also("frozen", side()) or {}).get("name"), "Frozen Drinks")
check("one drink is found by its name", flavor("honey butter rum"), ("Hot Cocktails", "Honey Butter Rum"))
check("or by the short word for it", [flavor(w) for w in ("toddy", "aperol", "hot chocolate")],
      [("Hot Cocktails", "Hot Honey Toddy"), ("Hot Cocktails", "Hot Aperol Cider"), ("Hot Cocktails", "Mexican Hot Chocolate")])
check("the frozen Mexican one is not mistaken for the hot one", flavor("mexican firing squad"), ("Frozen Drinks", "Mexican Firing Squad"))
lst = side(); row, fl = c.match_flavor("honey butter rum", lst); c.set_flavors(row, [f for f in c._flavors(row) if f != fl])
check("86 one and the other three stay", lst[0]["sub"], "Hot Honey Toddy \u00b7 Hot Aperol Cider \u00b7 Mexican Hot Chocolate")
check("the command itself is read as taking that drink off", c.parse("86 honey butter rum")[:2], ("remove", "honey butter rum"))
check("and putting one back", c.parse("add honey butter rum to hot cocktails")[:2], ("also_flavor_add", "hot cocktails"))

# ---- 13. the N/A kombucha on the draft line (Dec 3 2026) -------------------------------------------------------------
# Jules: "New NA Kombucha on tap in the usual spot", then "From On The Fence Kombucha (local out of Englewood)". Nothing
# read it and there was nowhere to put it; the how-to's "kombucha is now ..." would have overwritten Hard Kombucha.
# Now there is an N/A row (not on the wall, on the phone menu's N/A list) that only N/A words can reach.
def na_wall():
    return {"beers": [], "recent": [], "also": [
        {"name": "Hot Cocktails", "sub": "Hot Honey Toddy \u00b7 Honey Butter Rum", "price": "$11\u201312"},
        {"name": "Dry Cider", "sub": "2 Towns", "price": "$9"},
        {"name": "Hard Kombucha", "sub": "Boochcraft Kiwi Citrus", "price": "$9"},
        {"name": "N/A Kombucha", "sub": "On draft from On The Fence Kombucha, Englewood", "na": True}]}

def says(text, data=None):
    """What one Slack message does: (the hard row's line, the N/A row's line, the reply)."""
    d = data or na_wall()
    r = c.handle({"text": text, "ts": "1.000001", "user": "U1"}, d, [], "C0AQ68G7DRB")
    rows = {a["name"]: a for a in d["also"]}
    reply = (r[1][2] if r and r[1] else "") if isinstance(r, tuple) else ""
    return rows["Hard Kombucha"]["sub"], rows["N/A Kombucha"]["sub"], reply

HARD, NA0 = "Boochcraft Kiwi Citrus", "On draft from On The Fence Kombucha, Englewood"
h, n, r = says("New NA Kombucha on tap in the usual spot")
check("her message changes nothing", (h, n), (HARD, NA0))
check("and is answered with the line to type", "na kombucha is now" in r and NA0 in r, True)
check("the maker on its own line is still just talk", says("From On The Fence Kombucha (local out of Englewood)"), (HARD, NA0, ""))
h, n, r = says("na kombucha is now On The Fence Four Thieves")
check("the N/A line takes the new one", (h, n), (HARD, "On The Fence Four Thieves"))
check("and the reply says where it shows", "phone menu" in r and "Hard Kombucha is untouched" in r, True)
check("said with a colon instead", says("new na kombucha: On The Fence Four Thieves")[:2], (HARD, "On The Fence Four Thieves"))
check("or as N/A, or spelled out", [says(t)[:2] for t in ("N/A kombucha is now Rowdy Mermaid Ginger", "non-alcoholic kombucha is now Rowdy Mermaid Ginger")],
      [(HARD, "Rowdy Mermaid Ginger")] * 2)
check("plain kombucha is still the hard one", says("kombucha is now Boochcraft Grapefruit")[:2], ("Boochcraft Grapefruit", NA0))
check("86 kombucha empties the hard row only", says("86 kombucha")[:2], ("ask your bartender", NA0))
check("86 na kombucha empties the N/A line only", says("86 na kombucha")[:2], (HARD, "ask your bartender"))
check("it is back: asks what is on instead of hunting for a beer", "n/a kombucha is now" in says("na kombucha is back")[2], True)
d = na_wall(); d["also"] = d["also"][::-1]
check("none of it depends on the order of the rows", (says("kombucha is now Boochcraft Grapefruit", d)[:2], says("na kombucha is now On The Fence Four Thieves", d)[:2]),
      (("Boochcraft Grapefruit", NA0), ("Boochcraft Grapefruit", "On The Fence Four Thieves")))
d = na_wall(); d["also"] = [a for a in d["also"] if not a.get("na")]
r = c.handle({"text": "na kombucha is now On The Fence Four Thieves", "ts": "1.000001", "user": "U1"}, d, [], "C0AQ68G7DRB")
check("with no N/A row it says so and leaves Hard Kombucha alone", (d["also"][-1]["sub"], "no N/A line" in r[1][2]), (HARD, True))
check("N/A words never reach a wall row", [c.match_also(t, na_wall()["also"]) and c.match_also(t, na_wall()["also"])["name"] for t in ("na cider", "na cocktails", "n/a beer")], [None, None, None])
check("a word with na inside it is not N/A", [c.says_na(t) for t in ("nadare", "banana kombucha", "Tropical Snow Dance", "na kombucha", "N/A", "non-alc")], [False, False, False, True, True, True])

# ---- 14. what was 86'd from an Also Pouring row comes back with "is back" (Dec 3 2026) -----------------------------------
# "86 fireside cider" took the drink off the Hot Cocktails row, and "fireside cider is back" then went to the register,
# which said "already in stock" - the wall and the phone menu kept leaving it off. The row remembers now.
FOUR = "Hot Honey Toddy · Fireside Cider · Alpine Aperol Cider · Candy Cane Lane"
def hot_wall():
    return {"beers": [], "recent": [], "also": [
        {"name": "Hot Cocktails", "sub": FOUR, "price": "$10–12"},
        {"name": "Dry Cider", "sub": "2 Towns", "price": "$9"},
        {"name": "Seasonal Cider", "sub": "apple orange cranberry", "price": "$9"},
        {"name": "N/A Kombucha", "sub": NA0, "na": True}]}

def talk(d, *lines):
    """Slack messages in order on one wall -> (rows by name, the last reply)."""
    reply = ""
    for i, text in enumerate(lines):
        r = c.handle({"text": text, "ts": "2.%06d" % i, "user": "U1"}, d, [], "C0B3E5GF6UR")
        reply = (r[1][2] if r and r[1] else "") if isinstance(r, tuple) else ""
    return {a["name"]: a for a in d["also"]}, reply

rows, r = talk(hot_wall(), "86 fireside cider")
hot = rows["Hot Cocktails"]
check("86 one drink: off the row, and the row remembers it and where it stood",
      (hot["sub"], hot.get("off"), " · ".join(hot.get("order") or [])), ("Hot Honey Toddy · Alpine Aperol Cider · Candy Cane Lane", ["Fireside Cider"], FOUR))
check("and the reply says how to bring it back", "fireside cider is back" in r, True)
rows, r = talk(hot_wall(), "86 fireside cider", "fireside cider is back")
hot = rows["Hot Cocktails"]
check("it is back: in its own place, nothing left over on the row", (hot["sub"], sorted(hot.keys())), (FOUR, ["name", "price", "sub"]))
check("and the reply reads the row back", "*Fireside Cider* is back" in r and FOUR in r, True)
check("the short word works too", talk(hot_wall(), "86 fireside", "fireside is back")[0]["Hot Cocktails"]["sub"], FOUR)
rows, _ = talk(hot_wall(), "86 fireside cider", "86 candy cane lane", "fireside cider is back")
check("two off, the first one back: the other stays off", (rows["Hot Cocktails"]["sub"], rows["Hot Cocktails"].get("off")),
      ("Hot Honey Toddy · Fireside Cider · Alpine Aperol Cider", ["Candy Cane Lane"]))
rows, _ = talk(hot_wall(), "86 fireside cider", "86 candy cane lane", "fireside cider is back", "candy cane is back")
check("both back in any order: the list reads as it did", (rows["Hot Cocktails"]["sub"], "off" in rows["Hot Cocktails"], "order" in rows["Hot Cocktails"]), (FOUR, False, False))
rows, _ = talk(hot_wall(), "86 the toddy", "86 aperol cider", "86 fireside", "86 candy cane lane")
check("all four off one at a time: the row says to ask", rows["Hot Cocktails"]["sub"], "ask your bartender")
rows, _ = talk(hot_wall(), "86 the toddy", "86 aperol cider", "86 fireside", "86 candy cane lane", "aperol cider is back", "toddy is back")
check("and two come back in their old order", rows["Hot Cocktails"]["sub"], "Hot Honey Toddy · Alpine Aperol Cider")

rows, r = talk(hot_wall(), "86 hot cocktails")
check("86 the whole row: it remembers the line", (rows["Hot Cocktails"]["sub"], rows["Hot Cocktails"].get("held")), ("ask your bartender", FOUR))
check("and says how to put the same line back", "hot cocktails is back" in r, True)
rows, r = talk(hot_wall(), "86 hot cocktails", "hot cocktails are back")
check("the row is back as it read", (rows["Hot Cocktails"]["sub"], "held" in rows["Hot Cocktails"]), (FOUR, False))
check("and says so", "*Hot Cocktails* is back" in r and FOUR in r, True)
rows, _ = talk(hot_wall(), "86 candy cane lane", "86 hot cocktails", "hot cocktails are back")
check("a drink that was already off stays off when the row returns", rows["Hot Cocktails"]["sub"], "Hot Honey Toddy · Fireside Cider · Alpine Aperol Cider")
rows, _ = talk(hot_wall(), "86 candy cane lane", "86 hot cocktails", "hot cocktails are back", "candy cane lane is back")
check("until it is called back itself", rows["Hot Cocktails"]["sub"], FOUR)

rows, _ = talk(hot_wall(), "86 fireside cider", "cider is back")
check("'cider' means the cider row, never the hot one that is off", (rows["Hot Cocktails"]["sub"], rows["Dry Cider"]["sub"]),
      ("Hot Honey Toddy · Alpine Aperol Cider · Candy Cane Lane", "2 Towns"))
rows, _ = talk(hot_wall(), "86 dry cider", "dry cider is back")
check("a one-line row comes back the same way", (rows["Dry Cider"]["sub"], "held" in rows["Dry Cider"]), ("2 Towns", False))
rows, _ = talk(hot_wall(), "86 dry cider", "dry cider is now 2 Towns Pacific Pineapple")
check("a new line written over an 86'd row forgets the old one", (rows["Dry Cider"]["sub"], "held" in rows["Dry Cider"]), ("2 Towns Pacific Pineapple", False))
rows, _ = talk(hot_wall(), "86 fireside cider", "add fireside cider to hot cocktails")
check("'add X to the row' also returns it to its place", (rows["Hot Cocktails"]["sub"], "off" in rows["Hot Cocktails"]), (FOUR, False))
rows, _ = talk(hot_wall(), "86 fireside cider", "hot cocktails is now Hot Honey Toddy · Candy Cane Lane")
check("writing the row's line outright clears what it remembered", sorted(rows["Hot Cocktails"].keys()), ["name", "price", "sub"])
rows, r = talk(hot_wall(), "86 na kombucha", "na kombucha is back")
check("the N/A line comes back as it read", (rows["N/A Kombucha"]["sub"], "phone menu" in r), (NA0, True))
rows, _ = talk(hot_wall(), "86 na kombucha", "kombucha is back")
check("but not without the N/A word", rows["N/A Kombucha"]["sub"], "ask your bartender")
before = json.dumps(hot_wall(), sort_keys=True); d14 = hot_wall(); talk(d14, "candy cane lane is back")
check("a drink that was never 86'd: nothing on the panel moves", json.dumps(d14, sort_keys=True), before)

# ---- 15. Belle Luci (Dec 10 2026): "out of" as a tagline, "&amp;" on the menu, a wall line the TV never drew ---------------
d15 = {"beers": wall(), "recent": []}
out = c.handle({"ts": "15.0", "text": "New beer: Belle Luci - Italian Pilsner, 5.3%, 9bbl out of 10bbl, $7.50 for 16oz, $5.50 for 10oz"}, d15, [], "C0AQ68G7DRB")
bl = next((b for b in d15["beers"] if b["name"] == "Belle Luci"), None)
check("Belle Luci goes up", bl is not None)
if bl:
    check("'9bbl out of 10bbl' is a level, not a tagline", (bl.get("note"), bl["remainingOz"], bl["vesselLabel"]), (None, 35712, "10 BBL"))
    check("and the prices are the ones she typed", (bl["price"], bl["price10"]), (7.5, 5.5))
    check("the reply has no stray line", "out of" in out[1][2], False)
    out = c.handle({"ts": "15.1", "text": "Belle Luci wall line: crisp &amp; hoppy"}, d15, [], "C0AQ68G7DRB")
    check("a tagline with no note yet: one line, style first, a real ampersand", (bl.get("wall"), bl.get("note")), ("Italian Pilsner · crisp & hoppy", None))
    bl["note"] = "out of"                                   # the wall as it stood that afternoon
    out = c.handle({"ts": "15.2", "text": "Belle Luci wall line: crisp &amp; hoppy"}, d15, [], "C0AQ68G7DRB")
    check("a wall line replaces the tagline the TV draws", (bl["note"], bl["wall"]), ("crisp & hoppy", "Italian Pilsner · crisp & hoppy"))
    check("and the reply says what each screen reads", ("Italian Pilsner / crisp & hoppy" in out[1][2], "on the menu" in out[1][2]), (True, True))
    c.handle({"ts": "15.3", "text": "Belle Luci wall line: Italian Pilsner · snappy"}, d15, [], "C0AQ68G7DRB")
    check("a whole line is kept as typed, and its tail is the tagline", (bl["wall"], bl["note"]), ("Italian Pilsner · snappy", "snappy"))
    out = c.handle({"ts": "15.4", "text": "Belle Luci note: floral &amp; dry"}, d15, [], "C0AQ68G7DRB")
    check("a note is the TV's tagline and leaves the menu line alone", (bl["note"], bl["wall"], "on the wall." in out[1][2]), ("floral & dry", "Italian Pilsner · snappy", True))
check("6bbl out of a 10bbl", lvl("chela is back on, 6bbl out of a 10bbl")[:3], (23808, "tank10", "10 BBL"))
check("a mention still wakes it after unescaping", c.mentioned(c.unslack("<@U0C2GMAT8CD> 86 chela")), True)

# ---- 16. Jules's last weekend update (Dec 18 2026) ----------------------------------------------------------------------
# Four messages, four wrong lines on the wall in 25 minutes: "wall line: dark lager" kept its label; "0.33bbl in a 1/2bbl"
# left "in a 1" as the tagline; a bullet of news ("Velvet Ninja (Schwarzbier) is now on tap on the good side") was taken
# as a style change, and the TV said ON TAP ON THE GOOD SIDE under the beer; and "update Velvet Ninja to Schwarzbier",
# typed to repair it, went in as the tagline instead.
d16 = {"beers": wall(), "recent": []}
def say16(text, ts, d=None):
    return c.handle({"ts": ts, "text": text, "user": "U1"}, d16 if d is None else d, [], "C0AQ68G7DRB")
def beer16(name, d=None):
    return next((b for b in (d16 if d is None else d)["beers"] if b["name"] == name), None)
def quiet(out):
    return out is None or (out[0] is None and out[1] is None)

out = say16("New beer: Velvet Ninja - Schwarzbier, 4.8%, 9.1bbl in a 10bbl, $7.50 for 16oz, $5.50 for 10oz, wall line: dark lager", "16.0")
vn = beer16("Velvet Ninja")
check("Velvet Ninja goes up", vn is not None)
if vn:
    check("a wall line inside a new-beer message is the tagline, without its label", (vn.get("note"), vn.get("wall")), ("dark lager", "Schwarzbier · dark lager"))
    check("with the level, prices and style as typed", (vn["remainingOz"], vn["vesselLabel"], vn["price"], vn["price10"], vn["style"]), (36108, "10 BBL", 7.5, 5.5, "Schwarzbier"))
    check("and the reply does not read the label back", "wall line" in out[1][2].lower(), False)
out = say16("New beer: Kid Decibel - West Coast Lager, 5.6%, 0.33bbl in a 1/2bbl, $7.50 for 16oz, $5.50 for 10oz", "16.1")
kd = beer16("Kid Decibel")
check("Kid Decibel goes up", kd is not None)
if kd:
    check("'0.33bbl in a 1/2bbl' is a third of a barrel in a half-barrel keg, never the tagline 'in a 1'",
          (kd.get("note"), kd["remainingOz"], kd["vesselLabel"], kd["style"]), (None, 1309, "1/2 BBL", "West Coast Lager"))
    check("and the reply has no stray line", "in a 1\n" in out[1][2] or out[1][2].rstrip().endswith("in a 1"), False)
check("a hyphen inside a word is part of the word", (newbeer.parse_new_beer("New beer: Cold Front - Pale Ale, 5.4%, dry-hopped with Citra") or {}).get("note"), "dry-hopped with Citra")
p = newbeer.parse_new_beer("New beer: Half-Acre Daisy Cutter - Pale Ale, 5.2%, guest tap") or {}
check("and inside a name", (p.get("name"), p.get("style")), ("Half-Acre Daisy Cutter", "Pale Ale"))
check("the shapes it always read still read the same",
      [(x["name"], x["style"], x["abv"], x["note"]) for x in (newbeer.parse_new_beer(t) for t in (
          "New beer: Fresh Hop Pale \u2014 West Coast Pale Ale, 5.8%, piney and bright",
          "computa new tap Night Swim / Imperial Stout / 9.2% / coconut and cacao",
          "new beer Cold Snap Pils 5.0% crisp and dry",
          "New beer: Pilot Batch Kiwi Gose, 4.2%, tart and green",
          "New beer: Belle Luci - Italian Pilsner, 5.3%, 9bbl out of 10bbl"))],
      [("Fresh Hop Pale", "West Coast Pale Ale", 5.8, "piney and bright"), ("Night Swim", "Imperial Stout", 9.2, "coconut and cacao"),
       ("Cold Snap", "Pils", 5.0, "crisp and dry"), ("Pilot Batch Kiwi Gose", "Gose", 4.2, "tart and green"),
       ("Belle Luci", "Italian Pilsner", 5.3, "9bbl out of 10bbl")])

UPDATE16 = ("Hi my cutie patoots,\n\nMy final weekend update for ya:\n\n"
            "\u2022 Verboten guest tap has moved to the bad side and this is the final keg now that Plattmo is caught up\n"
            "\u2022 I put on a partial keg of Kid Decibel that we were holding for Goldspot, but that will be a one and done\n"
            "\u2022 Velvet Ninja (Schwarzbier) is now on tap on the good side\n"
            "\u2022 <@U0AQ7KXRKUN> Can you add buttons to Square for both beers, por favor!\n"
            "I love you all dearly and will be back to hang in the new year from the other side of the bar :kissing_heart::beers:")
before = json.dumps(d16, sort_keys=True)
out = say16(UPDATE16, "16.2")
check("the weekend update is news: nothing on the wall moves", json.dumps(d16, sort_keys=True), before)
check("and nothing is said back", quiet(out), True)
if vn:
    out = say16("Velvet Ninja is now on tap on the good side", "16.3")
    check("'is now on tap' on its own line is news too", (vn["style"], quiet(out)), ("Schwarzbier", True))
    check("so are the other ways of saying a beer is pouring", [c.parse(t) for t in (
        "Velvet Ninja is now pouring on tap 4", "velvet ninja is now available", "Velvet Ninja is now in the cooler", "velvet ninja is now tapped")], [None, None, None, None])
    out = say16("Plattmosphere is now caught up", "16.4")
    pm = beer16("Plattmosphere")
    check("words that are not a style leave the style alone, and the answer gives the line that sets one",
          (pm["style"], "plattmosphere style:" in ((out or (None, None))[1] or ("", "", ""))[2].lower()), ("Ale", True))
    before = json.dumps(d16, sort_keys=True)
    out = say16("Morning all\nPlattmosphere is now caught up\nsee you tonight", "16.5")
    check("inside a longer post the same words get no answer at all", (json.dumps(d16, sort_keys=True) == before, quiet(out)), (True, True))

    vn["style"] = "On Tap On The Good Side"                # the wall as it stood at 12:30
    out = say16("<@U0C2GMAT8CD> update Velvet Ninja to Schwarzbier", "16.6")
    check("'update X to <a style>' sets the style, not the tagline", (vn["style"], vn.get("note"), vn.get("wall")), ("Schwarzbier", "dark lager", "Schwarzbier · dark lager"))
    check("and is answered as a change", bool(out and out[0]), True)
    say16("velvet ninja style: dark lager", "16.7")
    check("'X style: Y' sets it, and the menu line follows", (vn["style"], vn.get("note"), vn.get("wall")), ("Dark Lager", "dark lager", "Dark Lager · dark lager"))
    say16("change the style of velvet ninja to a schwarzbier", "16.8")
    check("'change the style of X to Y'", (vn["style"], vn.get("wall")), ("Schwarzbier", "Schwarzbier · dark lager"))
    say16("Astronaut Amber is now Amber Ale", "16.9")
    check("'X is now <a style>' still changes a style", beer16("Astronaut Amber")["style"], "Amber Ale")
    say16("Madagascar Dream is now Vanilla Cream \u00b7 Nitro", "16.10")
    check("and a style with a dot in it", beer16("Madagascar Dream")["style"], "Vanilla Cream \u00b7 Nitro")
    out = say16("update platty lite to $7", "16.11")
    check("'update X to $7' is still a price", (beer16("Platty Lite")["price"], beer16("Platty Lite")["style"]), (7.0, "Ale"))
    check("'update X to' something that is not a style is left for the other readers", c.parse("update kombucha to Boochcraft Grapefruit"), None)
    check("nor is a question, a price, a tap or a wall line a style",
          [c.parse(t) for t in ("\u2022 switch the velvet ninja style to something else?", "change tropical snow dance to west coast ipa pricing",
                                "switch platty lite to the lager tap", "change the porter keg to the stout line", "update velvet ninja wall line to dark lager")],
          [None, None, None, None, None])
    check("a row of Also Pouring still takes any words, but not news of where it is",
          (c.parse("frozen drinks is now Gone Fishing"), c.parse("hard kombucha is now on tap")), (("flavor", "frozen drinks", "Gone Fishing"), None))
    check("what reads like a style and what does not",
          ([c.looks_like_style(t) for t in ("Schwarzbier", "West Coast IPA", "Vanilla Cream \u00b7 Nitro", "Witbier / Blanche", "Spiced Ale \u00b7 Nitro", "K\u00f6lsch", "Slow Pour Pils")],
           [c.looks_like_style(t) for t in ("on tap on the good side", "caught up", "my favorite", "pouring next to the IPA", "a great lager for $6")]),
          ([True] * 7, [False] * 5))
    out = say16("no such beer style: Schwarzbier", "16.12")
    check("a style for a beer that is not on: it says so and changes nothing", "Couldn't find" in ((out or (None, None))[1] or ("", "", ""))[2], True)

    say16("Verboten is on its final keg", "16.13")          # no Verboten on this wall: only the reading is checked
    check("'final keg' reads as last keg", [(c.parse(t) or ())[:2] for t in ("witbier is on its final keg", "Witbier final keg", "witbier is on last keg")],
          [("lastkeg", "witbier"), ("lastkeg", "Witbier"), ("lastkeg", "witbier")])

    # the same repair through the fallback reader: it has a style command now, and a style never lands as a tagline
    class _Resp:
        def __init__(self, body): self._b = body
        def read(self): return self._b
        def __enter__(self): return self
        def __exit__(self, *a): return False
    _real_open, _real_key = c.urllib.request.urlopen, c.ANTHROPIC_KEY
    def _fake_open(req, timeout=None):
        return _Resp(json.dumps({"content": [{"type": "text", "text": json.dumps({"commands": [
            {"action": "style", "item": "Velvet Ninja", "style": "black lager"}]})}]}).encode())
    try:
        c.ANTHROPIC_KEY = "test"; c.urllib.request.urlopen = _fake_open
        out = say16("hey can someone make velvet ninja say black lager for the style please", "16.14")
    finally:
        c.ANTHROPIC_KEY = _real_key; c.urllib.request.urlopen = _real_open
    check("a style from the fallback reader is a style", (vn["style"], vn.get("note"), vn.get("wall")), ("Black Lager", "dark lager", "Black Lager · dark lager"))
    check("and the thread says how it was read", "Read that as: Velvet Ninja style: black lager" in ((out or (None, None))[1] or ("", "", ""))[2], True)

# ---- 17. Paige's pumpkin prices (Dec 21 2026), and a bartender talking after a power cut (Dec 18) -------------------------
# Paige set the register to $5 and $3 at 11:04, then told Computa three ways in three minutes. None was understood: the
# first and third were answered with how to change a beer's STYLE, the second with "price of pumpkin isn't on the tap
# list - logged for Colby". The wall said $8 and $6 for twenty minutes while the register rang $5 and $3.
# Three nights earlier the power went out; Melissa wrote that she had the TV back on, "...and got it back on" was read
# as two beers coming back, she got twenty lines in reply and Colby got two DMs at 10:32pm.
d17 = {"beers": wall(), "recent": []}
gp = next(b for b in d17["beers"] if b["name"] == "Grandma's Pumpkin Pie")
_sent17 = []
def say17(text, ts, channel="C0B3E5GF6UR"):
    real = c.slack
    c.slack = lambda *a, **k: (_sent17.append((a, k)), {"ok": True})[1]
    try:
        return c.handle({"ts": ts, "text": text, "user": "U0AQ7KXRKUN"}, d17, [], channel)
    finally:
        c.slack = real
def said17(out):
    return ((out or (None, None))[1] or ("", "", ""))[2]
def dms17():
    return [k for a, k in _sent17 if k.get("channel") == c.COLBY]
def pumpkin(pint=8.0, ten=6.0):
    gp["price"], gp["price10"] = pint, ten
    del _sent17[:]; c._nudged.clear()

PAIGE17 = ["<@U0C2GMAT8CD> grandmas pumpkin pie is now $5 and $3 for 10oz ",
           "<@U0C2GMAT8CD> the price of pumpkin Is now $5 for pint and $3 for 10oz",
           "<@U0C2GMAT8CD> Grandmas Pumpkin Pie price is now $5 for pint and $3 for 10oz"]
for i, text in enumerate(PAIGE17):
    pumpkin()
    out = say17(text, "17.%d" % i)
    check("Paige's message %d, as typed: both prices land" % (i + 1), (gp["price"], gp["price10"]), (5.0, 3.0))
    r = said17(out)
    check("message %d: one line back with both prices and what they were, nothing about styles, no DM to Colby" % (i + 1),
          (bool(out and out[0]), "$5.00" in r and "$3.00" in r and "$8.00" in r and "$6.00" in r, "style" in r.lower(), "\n" in r.strip(), len(dms17())),
          (True, True, False, False, 0))
for text, want in (("pumpkin is now $5 a pint and $3 for a 10oz", (5.0, 3.0)),
                   ("grandma's pumpkin pie $5 pint, $3 10oz", (5.0, 3.0)),
                   ("grandmas pumpkin pie 10oz $3 and pint $5", (5.0, 3.0)),
                   ("pumpkin pints are now $5 and 10oz are $3", (5.0, 3.0)),
                   ("grandmas pumpkin pie is now $5 and $3", (5.0, 3.0)),
                   ("Grandma's Pumpkin Pie is now $5.50 for 16oz and $4.25 for 10 oz.", (5.5, 4.25)),
                   ("the price of pumpkin is now $5", (5.0, 6.0)),
                   ("pumpkin is now $5 for a pint", (5.0, 6.0)),
                   ("pumpkin is now $3 for 10oz", (8.0, 3.0)),
                   ("grandmas pumpkin pie is now $7", (7.0, 6.0)),
                   ("grandmas pumpkin pie 10oz is now $5", (8.0, 5.0))):
    pumpkin()
    out = say17(text, "17.2")
    check("'%s'" % text, (gp["price"], gp["price10"], bool(out and out[0])), want + (True,))
for text in ("pumpkin is now $3 and $5 for 10oz",                       # a 10oz that costs more than the pint
             "grandmas pumpkin pie is now $5, $4 and $3",               # three prices: which is which?
             "New Grandma's Pumpkin Pie price for 1/6 is $90 and $60",  # kegs, not pours
             "grandmas pumpkin pie crowlers are now $12 and $8",
             "grandmas pumpkin pie is now $50 and $30 for 10oz"):
    pumpkin()
    out = say17(text, "17.3")
    r = said17(out)
    check("no change, and an answer about prices, for '%s'" % text,
          (gp["price"], gp["price10"], bool(out and out[0]), bool(r), "style" in r.lower()), (8.0, 6.0, False, True, False))
pumpkin()
for text in ("pitchers are $13 and $15", "sold two pumpkin crowlers for $12 and $8", "that table tabbed out at $86", "a great lager for $6",
             "happy hour is now $1 off pints", "tips were $140 and $95 tonight", "I owe you $5"):
    out = say17(text, "17.4")
    check("people talking about money, not a price for the wall: '%s'" % text, (gp["price"], gp["price10"], quiet(out), len(dms17())), (8.0, 6.0, True, 0))
out = say17("Can you change pumpkin to $5 and $3 please", "17.5")
check("asked politely", (gp["price"], gp["price10"]), (5.0, 3.0))
pumpkin()
out = say17("wine is now $9\u201311", "17.6")
check("a price range for a row of Also Pouring is answered with how to set one, and is never written in as its flavor",
      ("also pouring" in said17(out).lower(), bool(out and out[0])), (True, False))
check("the readings that already worked are read the same",
      [c.parse(t) for t in ("nadare is now $8", "nadare 10oz is now $6", "Witbier is now $7.50 a pint", "platty lite = $6.50")],
      [("price", "nadare", 8.0), ("price10", "nadare", 6.0), ("price", "Witbier", 7.5), ("price", "platty lite", 6.5)])
check("a new beer with its two prices is still a new beer",
      (c.parse("New beer: Kid Decibel - West Coast Lager, 5.6%, 0.33bbl in a 1/2bbl, $7.50 for 16oz, $5.50 for 10oz") or ("",))[0], "newbeer")
check("and a row of Also Pouring with a price is still that",
      [(c.parse(t) or ("",))[0] for t in ("add hot cocktails to also pouring $11\u201312", "hot cocktails to also pouring $10\u201312")], ["also_add", "also_add"])

# the power cut
pumpkin()
before17 = json.dumps(d17, sort_keys=True)
out = say17("Power went out and came back on but I cant figure out how to turn the beer screen back on", "17.20", "C0AQ68G7DRB")
check("'the power came back on but ...' is talk", (json.dumps(d17, sort_keys=True) == before17, quiet(out), len(dms17())), (True, True, 0))
out = say17("Nevermind I pressed some buttons and got it back on", "17.21", "C0AQ68G7DRB")
check("'...and got it back on' is talk too: nothing changes, nothing is said, nobody is DM'd",
      (json.dumps(d17, sort_keys=True) == before17, quiet(out), len(dms17())), (True, True, 0))
for text in ("finally got the heat back on", "I think we have wifi back on", "ok it's back on", "the music is back on!"):
    del _sent17[:]; c._nudged.clear()
    out = say17(text, "17.22", "C0AQ68G7DRB")
    check("'%s': talk" % text, (json.dumps(d17, sort_keys=True) == before17, quiet(out), len(dms17())), (True, True, 0))
del _sent17[:]; c._nudged.clear()
out = say17("chela morena is back on", "17.23")
check("a beer name it does not know still gets help, and Colby still hears about it",
      ("isn't on the recently-off list" in said17(out), len(dms17())), (True, 1))
del _sent17[:]; c._nudged.clear()
out = say17("<@U0C2GMAT8CD> got it back on", "17.24")
check("and anything said to Computa by name is answered", bool(said17(out)), True)

# ---- 18. Melissa and the seasonal cider (Dec 22 2026) -----------------------------------------------------------------------
# The bar ran out. "86 seasonal cider please" got a tick, and the row stayed on the wall and the phone menu with "ask your
# bartender" under it. "86 the seasonal cider completely off the board": the same, and a second empty commit. Then
# "86 ask your bartender", answered with a list of everything pouring. The words that did take a row down ("remove
# seasonal cider from also pouring") were in a reply the bot does not post. 86 means gone: a row with nothing left under it
# is off the board, keeps its place and its line, and is back when someone says so.
ALSO18 = [{"name": "Hot Cocktails", "sub": "Hot Honey Toddy \u00b7 Fireside Cider \u00b7 Alpine Aperol Cider \u00b7 Candy Cane Lane", "price": "$10\u201312"},
          {"name": "Dry Cider", "sub": "2 Towns", "price": "$9"}, {"name": "Hard Italian Soda", "sub": "Bravazzi Lemonata", "price": "$9"},
          {"name": "Wine", "sub": "red \u00b7 white \u00b7 ros\u00e9", "price": "$9\u201311"}, {"name": "Transfusion", "sub": "Seasonal cider draft", "price": "$12"},
          {"name": "Frozen Drinks", "sub": "Mexican Firing Squad", "price": "$12"}, {"name": "Seasonal Cider", "sub": "apple orange cranberry", "price": "$9"},
          {"name": "Hard Kombucha", "sub": "hibiscus lemonade", "price": "$9"},
          {"name": "N/A Kombucha", "sub": "On draft from On The Fence Kombucha, Englewood", "na": True}]
d18 = {"beers": wall(), "recent": [], "also": json.loads(json.dumps(ALSO18))}
def say18(text, ts):
    del _sent17[:]; c._nudged.clear()
    real = c.slack
    c.slack = lambda *a, **k: (_sent17.append((a, k)), {"ok": True})[1]
    try:
        return c.handle({"ts": ts, "text": text, "user": "U0AQE21GCPN"}, d18, [], "C0AQ68G7DRB")
    finally:
        c.slack = real
def row18(name):
    return next((a for a in d18["also"] if a["name"] == name), None)
def shown18():
    return [a["name"] for a in d18["also"] if not a.get("na") and not a.get("out")]

out = say18("<@U0C2GMAT8CD> 86 seasonal cider please", "18.0")
sc18 = row18("Seasonal Cider")
check("86 a row: it is off the board, not left up with 'ask your bartender'", (bool(sc18.get("out")), "Seasonal Cider" in shown18(), len(shown18())), (True, False, 7))
check("it keeps its place, its price and its line for when it returns",
      ([a["name"] for a in d18["also"]].index("Seasonal Cider"), sc18.get("held"), sc18.get("price")), (6, "apple orange cranberry", "$9"))
check("one line back - a tick in Slack - and it does not say 'ask your bartender'",
      (bool(out and out[0]), "\n" in said17(out).strip(), said17(out).startswith(":white_check_mark:"), "ask your bartender" in said17(out)), (True, False, True, False))
out = say18("<@U0C2GMAT8CD> 86 the seasonal cider completely off the board", "18.1")
check("said again: nothing to change, and it says the row is already off", (bool(sc18.get("out")), bool(out and out[0]), "already off" in said17(out)), (True, False, True))
ww = c.whats_where(d18)
check("it is no longer listed as pouring", ("Seasonal Cider" in ww.split("Also pouring:")[1].split("\n")[0], "Off the panel: Seasonal Cider" in ww), (False, True))
out = say18("seasonal cider is back", "18.2")
check("'is back' returns it to its place with its line", (sc18.get("out"), sc18.get("held"), sc18["sub"], shown18().index("Seasonal Cider")), (None, None, "apple orange cranberry", 6))
say18("86 seasonal cider", "18.3"); say18("seasonal cider is now pear ginger", "18.4")
check("a new flavor puts the row back on with it", (sc18.get("out"), sc18["sub"], sc18.get("held")), (None, "pear ginger", None))

say18("86 fireside cider", "18.5")
hc18 = row18("Hot Cocktails")
check("one drink of four: the row stays, without it", (hc18.get("out"), "Fireside" in hc18["sub"], len(c._flavors(hc18))), (None, False, 3))
out = say18("86 mexican firing squad", "18.6")
fd18 = row18("Frozen Drinks")
check("the last drink under a row: the row goes with it", (fd18.get("out"), "Frozen Drinks" in shown18(), "ask your bartender" in said17(out)), (True, False, False))
say18("mexican firing squad is back", "18.7")
check("and the row is back when the drink is", (fd18.get("out"), fd18["sub"], "Frozen Drinks" in shown18()), (None, "Mexican Firing Squad", True))

d18["also"].insert(2, {"name": "Hard Seltzer", "sub": "ask your bartender", "price": "$9"})      # a row someone added with nothing under it
out = say18("<@U0C2GMAT8CD> 86 ask your bartender", "18.8")
check("'86 ask your bartender' takes off the one row that says it", (row18("Hard Seltzer").get("out"), bool(out and out[0])), (True, True))
out = say18("<@U0C2GMAT8CD> 86 ask your bartender", "18.9")
check("and when no row says it: one line, no list of everything pouring, nothing logged for Colby",
      (bool(said17(out)), "\n" in said17(out).strip(), bool(out and out[0]), len(dms17())), (True, False, False, 0))
say18("hard seltzer is back", "18.10")
check("a row that was off with nothing under it comes back as it was", (row18("Hard Seltzer").get("out"), row18("Hard Seltzer")["sub"]), (None, "ask your bartender"))
say18("86 na kombucha", "18.11")
check("an N/A line lives on the phone menu, not the wall: it empties as before and is never marked out",
      (row18("N/A Kombucha").get("out"), row18("N/A Kombucha")["sub"]), (None, "ask your bartender"))
say18("86 wine", "18.12"); say18("remove wine from also pouring", "18.13")
check("'remove X from also pouring' still deletes a row for good", row18("Wine"), None)

# Bringing a row back must not be a second dead end. Each of these is something a bartender could reasonably type for a row
# that is off the board; before, the first three got a tick and the row stayed off, or a page about brand-new beers.
def reset18():
    d18["also"] = json.loads(json.dumps(ALSO18)); d18["recent"] = []
def q18():
    """What the last message put in Colby's queue / DMs: a question the bot can answer itself should add neither."""
    return len(dms17())
reset18(); say18("86 seasonal cider", "18.20")
out = say18("<@U0C2GMAT8CD> seasonal cider to also pouring $10", "18.21")
sc18 = row18("Seasonal Cider")
check("'seasonal cider to also pouring $10' for a row that is off: it is back on, with its line and the new price",
      (sc18.get("out"), sc18["sub"], sc18["price"], sc18.get("held"), "Seasonal Cider" in shown18()), (None, "apple orange cranberry", "$10", None, True))
reset18(); say18("86 seasonal cider", "18.22")
out = say18("<@U0C2GMAT8CD> add seasonal cider to also pouring", "18.23")
sc18 = row18("Seasonal Cider")
check("'add seasonal cider to also pouring': back on as it was", (sc18.get("out"), sc18["sub"], sc18["price"]), (None, "apple orange cranberry", "$9"))
reset18(); say18("86 seasonal cider", "18.24")
qq = []
real18 = c.slack; c.slack = lambda *a, **k: (_sent17.append((a, k)), {"ok": True})[1]
try:
    del _sent17[:]; c._nudged.clear()
    out = c.handle({"ts": "18.25", "text": "<@U0C2GMAT8CD> add seasonal cider", "user": "U0AQE21GCPN"}, d18, qq, "C0AQ68G7DRB")
finally:
    c.slack = real18
sc18 = row18("Seasonal Cider")
check("'add seasonal cider': the same, and no lecture about brand-new beers, nothing logged, no DM",
      (sc18.get("out"), sc18["sub"], "isn't a beer I know" in said17(out), len(qq), len(dms17())), (None, "apple orange cranberry", False, 0, 0))
reset18(); say18("86 seasonal cider", "18.26")
say18("<@U0C2GMAT8CD> seasonal cider to also pouring: pear ginger $10", "18.27")
sc18 = row18("Seasonal Cider")
check("with a new line and price: on, reading the new line", (sc18.get("out"), sc18["sub"], sc18["price"], sc18.get("held")), (None, "pear ginger", "$10", None))
reset18(); say18("<@U0C2GMAT8CD> dry cider to also pouring $10", "18.28")
check("a price for a row that is on changes the price and nothing else", (row18("Dry Cider")["sub"], row18("Dry Cider")["price"], row18("Dry Cider").get("out")), ("2 Towns", "$10", None))

# Two cider rows. "cider" alone means whichever one the sentence can be about; when it could be either, ask - a wrong
# guess now takes a row off the wall.
reset18(); say18("86 seasonal cider", "18.30")
out = say18("cider is back", "18.31")
check("'cider is back' with one cider off: that one returns, the other is untouched",
      (row18("Seasonal Cider").get("out"), row18("Seasonal Cider")["sub"], row18("Dry Cider")["sub"], row18("Dry Cider").get("out")), (None, "apple orange cranberry", "2 Towns", None))
reset18(); say18("86 dry cider", "18.32")
out = say18("<@U0C2GMAT8CD> 86 cider", "18.33")
check("'86 cider' with one cider already off: it means the one still on",
      (row18("Seasonal Cider").get("out"), row18("Dry Cider").get("out"), "already off" in said17(out)), (True, True, False))
out = say18("<@U0C2GMAT8CD> cider is back", "18.34")
check("'cider is back' with both off: it asks which, changes nothing, and does not page Colby",
      (bool(out and out[0]), ":grey_question:" in said17(out), "Dry Cider" in said17(out) and "Seasonal Cider" in said17(out), row18("Dry Cider").get("out"), row18("Seasonal Cider").get("out"), len(dms17())),
      (False, True, True, True, True, 0))
say18("dry cider is back", "18.35")
check("and the answer settles it", (row18("Dry Cider").get("out"), row18("Dry Cider")["sub"], row18("Seasonal Cider").get("out")), (None, "2 Towns", True))
reset18()
out = say18("<@U0C2GMAT8CD> 86 cider", "18.36")
check("'86 cider' with both ciders on: it asks which one and takes neither off",
      (bool(out and out[0]), ":grey_question:" in said17(out), "Dry Cider" in said17(out) and "Seasonal Cider" in said17(out), len(shown18()), len(dms17())), (False, True, True, 8, 0))
out = say18("<@U0C2GMAT8CD> 86 dry cider", "18.37")
check("a row named outright is never a question", (row18("Dry Cider").get("out"), row18("Seasonal Cider").get("out"), said17(out).startswith(":white_check_mark:")), (True, None, True))
reset18(); say18("86 kombucha", "18.38")
check("'86 kombucha' still means the hard one, never the N/A line", (row18("Hard Kombucha").get("out"), row18("N/A Kombucha")["sub"]), (True, "On draft from On The Fence Kombucha, Englewood"))

# A row that left because its last drink was 86'd comes back with that drink, not with "ask your bartender".
reset18(); say18("86 mexican firing squad", "18.40")
out = say18("frozen drinks are back", "18.41")
fd18 = row18("Frozen Drinks")
check("'frozen drinks are back' after its one drink was 86'd: the row returns reading that drink",
      (fd18.get("out"), fd18["sub"], fd18.get("off"), "Frozen Drinks" in shown18()), (None, "Mexican Firing Squad", None, True))
reset18()
for i, t in enumerate(["86 hot honey toddy", "86 fireside cider", "86 alpine aperol cider", "86 candy cane lane"]):
    say18(t, "18.5%d" % i)
hc18 = row18("Hot Cocktails")
check("four drinks 86'd one at a time: the row goes with the last", (hc18.get("out"), "Hot Cocktails" in shown18()), (True, False))
out = say18("hot cocktails are back", "18.54")
check("'hot cocktails are back': on with the last one off, and it says in the thread how to return the rest",
      (hc18.get("out"), hc18["sub"], "Fireside Cider" in said17(out), "\n" in said17(out).strip() or not said17(out).startswith(c.QUIET_OK)), (None, "Candy Cane Lane", True, True))
say18("fireside cider is back", "18.55")
check("and each of the others returns to its own place", hc18["sub"], "Fireside Cider \u00b7 Candy Cane Lane")

# "what's pouring" names a row that is off and the words that return it: an 86 is answered with a tick, which says neither.
reset18()
out = say18("<@U0C2GMAT8CD> what's pouring", "18.60")
check("nothing off: the answer does not mention the panel", "Off the Also Pouring panel" in said17(out), False)
say18("86 seasonal cider", "18.61")
out = say18("<@U0C2GMAT8CD> what's pouring", "18.62")
check("a row off: it is named, with how to bring it back", ("Off the Also Pouring panel:* Seasonal Cider" in said17(out), '"seasonal cider is back"' in said17(out)), (True, True))

# Dec 30 2026: "pistachio cream ale is back on tap" was answered "already in stock at the register" and Nutorious stayed
# off the wall for a day: nothing tied the name everyone uses to the name on the tank. beers.json carries it as "aka".
nut19 = {"id": "nutorious", "name": "Nutorious", "style": "Pistachio Cream Ale", "price": 8.5, "price10": 6.25, "vessel": "tank10",
         "vesselLabel": "10 BBL", "remainingOz": 5158, "offSince": "2026-11-30", "aka": ["Pistachio", "Pistachio Cream Ale", "Pistachio Cream"]}
d18["beers"] = [b for b in d18["beers"] if b["name"] != "Nutorious"]; d18["recent"] = [nut19]
say18("<@U0C2GMAT8CD> pistachio cream ale is back on tap", "19.0")
check("'pistachio cream ale is back on tap': Nutorious is on the wall", [b["name"] for b in d18["beers"] if b["name"] == "Nutorious"], ["Nutorious"])
check("a 4-pack is never the tap", [c.match_beers(t, d18["beers"]) for t in ("pistachio 4 packs", "pistachio 4-pack", "nutorious four packs")], [[], [], []])
check("and the tap is still found by either name", [c.match_beer(t, d18["beers"])["name"] for t in ("pistachio", "nutorious", "the pistachio keg")], ["Nutorious"] * 3)

print("%d passed, %d failed" % (PASS[0], len(FAIL)))
for f in FAIL:
    print("  FAIL " + f)
sys.exit(1 if FAIL else 0)
