#!/usr/bin/env python3
"""
computa.py - Platt Park Brewing
Slack #bar-only + #brew-x-bar -> beers.json -> GitHub -> live board + menu

THE CHAIN
  bartender types "86 chela"
    -> this script sees it (polls every 90s)
    -> rewrites beers.json
    -> commits it to the liveboard repo
    -> the board sees the new stamp within 60s and reloads
  About 90 seconds typical. Nobody downloads or uploads anything.

UNDERSTANDS
  86 chela / chela kicked / chela blew     remove it
  chela is back on                         restore it with all its data
  chela is on last keg                     half-barrel + LAST KEG sash
  boochcraft is now kiwi citrus            swap a flavor line
  velvet ninja style: Schwarzbier          a beer's style ("update velvet ninja to Schwarzbier" too); "X is now on tap ..."
                                           is news, and changes nothing
  pumpkin is now $5 and $3 for 10oz        both prices in one line, labels before or after ("the price of pumpkin is now
                                           $5 for pint and $3 for 10oz"); one price works too ("pumpkin is now $5")
  86 fireside cider / fireside cider is back   one drink under an Also Pouring row: off the row / back in its place
  86 seasonal cider / seasonal cider is back   a whole row: off the wall and the phone menu / back in its place with its
                                           line. A row is also off when its last drink is 86'd. "add seasonal cider" and
                                           "seasonal cider to also pouring $9" bring it back too. Words that fit two rows
                                           ("86 cider") get asked which. ("remove X from also pouring" deletes a row for good.)
  na kombucha is now On The Fence ...      the N/A kombucha on the draft line (phone menu, under N/A - not the wall)
  nutorious medal: US Open gold 2026       plaque on the tank + menu line (DIBC etc. = record only)
  take the bronze off nutorious wall       older medal steps down to the menu line
  computa add <thing>                      queued for a human
  86 kettle chips / wings are back         food & anything at the register: sold out / back on
                                           Square Online (gatesdeli.com) and DoorDash follow (square.py)
  86 all wings                             every item with that word
  every beers.json change                  mirrored to plattparkbrewing.com's beer list (spothopper.py)

DESIGN RULE
  Removing is automatic. Adding is not - a new beer needs a price, colour,
  vessel and volume only a person can supply. Adds get logged and answered
  in-thread so the bartender knows it landed.

  Removed beers move to a "recent" list inside beers.json so "back on"
  restores the full record instead of making anyone retype it.

SETUP
  export SLACK_BOT_TOKEN="xoxb-..."    # channels:history, chat:write
  export GITHUB_TOKEN="ghp_..."        # repo scope
  python3 computa.py           # one pass
  python3 computa.py --watch   # poll forever (run on the Beelink)
  python3 computa.py --dry     # parse and print, change nothing
"""

import os, re, sys, json, time, base64, urllib.request, urllib.parse, urllib.error
try:
    import newbeer
except ImportError:
    newbeer = None
try:
    import square            # 86 -> sold out at the register / gatesdeli.com / DoorDash (needs SQUARE_ACCESS_TOKEN)
except ImportError:
    square = None
try:
    import spothopper        # beers.json -> the website's beer list (needs SPOTHOPPER_EMAIL/PASSWORD)
except ImportError:
    spothopper = None
try:
    import briefs            # 10:30 pre-shift brief + Sunday 4pm outlook (briefs.py)
except ImportError:
    briefs = None
from datetime import datetime, timezone

CHANNELS = {                       # every channel Computa listens in
    "C0B3E5GF6UR": "bar-only",     # bartenders: 86s, last keg, back on
    "C0AQ68G7DRB": "brew-x-bar",   # brewers (Jules, Greg): new beers
    "C0CALA09Z35": "board",        # Oct 20 2026: the admin side - levels, panel edits, tests, shadow reports
}
BOARD_CHANNEL = "C0CALA09Z35"
ALERT_CHANNEL = BOARD_CHANNEL      # health warnings go to #board, never the bartenders' channel
ON_CALL = "U0AQDQ7JH5G"            # Christian: gets a DM when Computa breaks, and texts Colby
REPO       = "PlattPark/liveboard"
BEERS_PATH = "beers.json"
STATE_PATH = "computa_state.json"
# Throttle clocks ("when did I last check X") live OUTSIDE the repo. They tick every few minutes, and a commit that
# only moves a clock still republishes the whole site: before Nov 2026 that was ~530 commits a day, every one a
# Pages deploy, and every deploy made the wall reload. Losing this file (a new run) just means one early check.
import tempfile
TIMERS_PATH = os.environ.get("COMPUTA_TIMERS") or os.path.join(tempfile.gettempdir(), "computa_timers.json")
QUEUE_PATH = "computa_queue.json"
POLL_SEC   = 90

SLACK_TOKEN  = os.environ.get("SLACK_BOT_TOKEN", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
DRY = "--dry" in sys.argv

VESSELS = {"1/2 BBL": ("keg-half", 1984), "1 BBL": ("keg", 3968),
           "10 BBL": ("tank10", 39680), "20 BBL": ("tank20", 79360)}


def slack(method, **params):
    if not SLACK_TOKEN:
        sys.exit("ERROR: set SLACK_BOT_TOKEN")
    req = urllib.request.Request(
        "https://slack.com/api/" + method,
        data=urllib.parse.urlencode(params).encode(),
        headers={"Authorization": "Bearer " + SLACK_TOKEN,
                 "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.load(r)
    if not out.get("ok"):
        print("  ! slack %s: %s" % (method, out.get("error")))
    return out


def gh(path, method="GET", payload=None):
    if not GITHUB_TOKEN:
        sys.exit("ERROR: set GITHUB_TOKEN")
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/%s" % (REPO, path),
        data=json.dumps(payload).encode() if payload else None,
        method=method,
        headers={"Authorization": "Bearer " + GITHUB_TOKEN,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "computa"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print("  ! github %s: %s" % (e.code, e.read().decode()[:200]))
        return None


REQUIRED = ("id", "name", "price", "color", "vessel", "remainingOz")

def validate(data):
    """Refuse to publish anything the board can't render."""
    if not isinstance(data, dict) or not isinstance(data.get("beers"), list):
        return False
    ids = set()
    for b in data["beers"]:
        if not isinstance(b, dict) or any(k not in b for k in REQUIRED):
            return False
        if b["id"] in ids:
            return False
        ids.add(b["id"])
    return True


HEALTH_PATH = "computa_health.json"
ALERT_AFTER = 5          # consecutive failures (~7.5 min) before one alert post

def health(status):
    h = load_json(HEALTH_PATH, {"fails": 0, "alerted": False})
    now = datetime.now().isoformat(timespec="seconds")
    if status == "ok":
        if h.get("alerted"):
            slack("chat.postMessage", channel=ALERT_CHANNEL,
                  text=":white_check_mark: Computa is back and caught up.")
            slack("chat.postMessage", channel=ON_CALL, text=":white_check_mark: Computa is back - nothing to do.")
        h = {"fails": 0, "alerted": False, "last_ok": now}
    else:
        h["fails"] = h.get("fails", 0) + 1
        h["last_error"] = status
        h["last_fail"] = now
        if h["fails"] >= ALERT_AFTER and not h.get("alerted"):
            msg = (":warning: Computa can't update the wall right now (%s). The board and menu are frozen as they "
                   "are until it's fixed - 86s still work at the register as normal. Christian: please text Colby. "
                   "I'll post here when it's back." % status)
            slack("chat.postMessage", channel=ALERT_CHANNEL, text=msg)
            slack("chat.postMessage", channel=ON_CALL, text=msg)
            h["alerted"] = True
    if not DRY:
        # only touch the file when fails/alerted actually change - the loop
        # runs every 90s and a rewrite per cycle would mean a commit per cycle
        prev = load_json(HEALTH_PATH, {})
        if (prev.get("fails"), prev.get("alerted")) != (h["fails"], h["alerted"]) or not prev:
            json.dump(h, open(HEALTH_PATH, "w"), indent=1)


def fetch_beers():
    d = gh("contents/" + BEERS_PATH)
    if not d:
        sys.exit("Could not read beers.json from GitHub.")
    return json.loads(base64.b64decode(d["content"]).decode()), d["sha"]


def commit_beers(data, sha, message):
    data["updated"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    data["updatedBy"] = message
    body = json.dumps(data, indent=1, ensure_ascii=False)
    if DRY:
        print("  [dry] would commit: " + message)
        return True
    return bool(gh("contents/" + BEERS_PATH, "PUT", {
        "message": "computa: " + message,
        "content": base64.b64encode(body.encode()).decode(),
        "sha": sha}))


WAKE = r"(?:computa+h?|computer)"
REMOVE_RE  = re.compile(r"(?:^|\b)(?:86|eighty[- ]?six)\b[:\s]*(?:the\s+)?(?P<item>.{2,48}?)"
                        r"(?:\s+(?:please|pls|thx|thanks|for now))?"
                        r"(?:\s+(?:until|til|till|thru|through)\b.*)?[.!]?\s*$", re.I)
KICKED_RE  = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:just\s+)?(?:is\s+|has\s+)?"
                        r"(?:kicked|blew|blown|tapped\s+out|ran\s+out|is\s+out|gone)\b[.!]?\s*$", re.I)
BACK_RE    = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:(?:is|are)\s+back(?:\s+on|\s+in\s+stock)?|back\s+on|back\s+in\s+stock|on\s+again|pouring\s+again|back[.!]?$)\b", re.I)
NOLASTKEG_RE = re.compile(r"(?:^(?:remove|clear|take\s+off|drop)\s+(?:the\s+)?(?:last|final)\s*keg(?:\s+sash)?\s+(?:from|off|on)\s+(?:the\s+)?(?P<item>.{2,48}?)"
                          r"|^(?:the\s+)?(?P<item2>.{2,48}?)\s+(?:is\s+)?(?:not|no\s+longer)\s+(?:on\s+)?(?:its\s+)?(?:last|final)\s*keg"
                          r"|^(?:the\s+)?(?P<item3>.{2,48}?)\s+(?:last|final)\s*keg\s+(?:sash\s+)?off"
                          r"|^(?:the\s+)?(?P<item4>.{2,48}?)\s+should\s*(?:n'?t|\s+not)\s+(?:say|be|show|read)\s+(?:on\s+)?(?:last|final)\s*keg)[.!]?\s*$", re.I)
PRICE10_RE = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+10\s*oz\s+(?:is\s+now|now|is|=|->|to)\s+\$\s*(?P<price>\d+(?:\.\d{1,2})?)[.!]?\s*$", re.I)
# "Also Pouring" panel (ciders, kombucha, wine, cocktails) - lives in beers.json["also"]; seeded from this list the first time a command touches it
ALSO_DEFAULT = [
    {"name": "BrightCider",      "sub": "2 Towns \u00b7 dry cider",      "price": "$9"},
    {"name": "Pumpkin Cider",    "sub": "2 Towns \u00b7 seasonal",       "price": "$9"},
    {"name": "Hard Kombucha",    "sub": "Boochcraft kiwi citrus",       "price": "$9"},
    {"name": "Hard Italian Soda","sub": "Bravazzi",                     "price": "$9"},
    {"name": "Wine",             "sub": "red \u00b7 white \u00b7 ros\u00e9", "price": "$9\u201311"},
    {"name": "Draft Cocktail",   "sub": "Craftwell peach mojito",       "price": "$12"},
    {"name": "Frozen Drinks",    "sub": "Mexican Firing Squad",         "price": "$12"},
]
# Dec 3 2026 - how the crew actually says it. "New NA Kombucha on tap in the usual spot" was Jules's whole message; who
# makes it came in the next one. With something after a colon or dash it is a change ("new na kombucha: On The Fence
# Four Thieves"); with nothing after it, the answer is the one line to type - never silence.
NA_NEW_RE = re.compile(r"^(?:(?:we(?:'ve|\s+have)\s+(?:got\s+)?|there'?s\s+|got\s+)?(?:a\s+)?(?:new|fresh)\s+)?(?P<cat>(?:n\s*/\s*a|na|non[\s-]?alc(?:oholic)?)\s+(?:draft\s+)?(?:kombucha|booch))"
                       r"(?:\s+keg)?(?:\s+(?:is\s+)?(?:now\s+)?(?:on\s+tap|on\s+draft|tapped|on|up|pouring))?(?:\s+(?:in|on)\s+(?:the|its)\s+(?:usual|same|normal|regular)\s+(?:spot|tap|line|handle))?"
                       r"\s*(?:[:\u2014\u2013-]\s*(?P<what>\S.{1,70}?))?[.!]?\s*$", re.I)
ALSO_RM_RE  = re.compile(r"^(?:(?:remove|take|drop|pull|delete)\s+(?P<item>.{2,40}?)\s+(?:off|from|off\s+of|out\s+of)\s+(?:the\s+)?(?:also\s+pouring|side\s+panel|also\s+list)|also\s+pouring\s*[:\-]\s*(?:remove|drop|delete)\s+(?P<item2>.{2,40}?))[.!]?\s*$", re.I)
CAT_FLAVOR_RE = re.compile(r"^(?:the\s+)?(?:new\s+)?(?P<cat>[a-z][a-z' ]{1,28}?)\s+flavou?r\s+(?:is|=|:)\s+(?:now\s+)?(?:a\s+)?(?P<flavor>.{2,40}?)[.!]?\s*(?::\S+:\s*)*$", re.I)
REPL_FROM_RE  = re.compile(r"^(?:can\s+you\s+|please\s+)?(?:replace|swap|change)\s+(?:the\s+)?(?P<cat>.{2,30}?)\s+from\s+(?P<old>.{2,40}?)\s+to\s+(?:be\s+)?(?P<new>.{2,50}?)[.!?]?\s*$", re.I)
REPLACES_RE   = re.compile(r"^(?P<new>.{2,50}?)\s+(?:replaces?|instead\s+of|in\s+place\s+of)\s+(?:the\s+)?(?P<old>.{2,50}?)[.!]?\s*$", re.I)
ALSO_RM_ROW_RE = re.compile(r"^(?:remove|take)\s+(?:the\s+)?(?P<item>.{2,30}?)\s+(?:off|from|out\s+of)\s+(?:the\s+)?(?:also\s+pouring|side\s+panel|also\s+list)(?:\s+(?:panel|row))?[.!]?\s*$", re.I)
ALSO_FLAVOR_ADD_RE = re.compile(r"^(?:add|put)\s+(?P<flavor>.{2,40}?)\s+(?:to|on|under|in)\s+(?:the\s+)?(?P<cat>(?!menu\b|board\b|wall\b|tap\s*list\b|list\b|taps\b|also\s+pouring\b|side\s+panel\b).{2,30}?)[.!]?\s*$", re.I)
ALSO_REPLACE_RE = re.compile(r"^(?:replace|swap)\s+(?:the\s+)?(?P<old>.{2,40}?)\s+(?:with|for)\s+(?P<new>[^:,$\u2014]{2,40}?)(?:\s*[:,\-\u2014]\s*(?P<sub>[^$]{0,70}?))?(?:\s*,?\s*\$\s*(?P<price>\d+(?:\.\d+)?(?:\s*[-\u2013]\s*\d+(?:\.\d+)?)?))?[.!]?\s*$", re.I)
ALSO_ADD_RE = re.compile(r"^(?:add\s+)?(?P<item>.{2,40}?)\s+to\s+(?:the\s+)?(?:also\s+pouring|side\s+panel|also\s+list)(?:\s*[:,\-\u2014]\s*(?P<sub>[^$]{0,70}?))?(?:\s*\$\s*(?P<price>\d+(?:\.\d+)?(?:\s*[-\u2013]\s*\d+(?:\.\d+)?)?))?[.!]?\s*$", re.I)

def style_case(text):
    """Title-case a style but keep the beer acronyms upright: IPA, DIPA, APA, NA, ESB, NEIPA, Marzen stays as typed."""
    KEEP = {"ipa", "dipa", "tipa", "apa", "na", "esb", "neipa", "ddh", "bbl", "n/a"}
    out = []
    for w in (text or "").split():
        core = w.strip("()·,")
        out.append(w.upper() if core.lower() in KEEP else (w if w[:1].isupper() and w[1:].islower() else w.title()))
    return " ".join(out)

def could_be_style(text):
    """The shape of a style: a few words, not a question, not where a beer is or what it costs."""
    t = (text or "").strip()
    return bool(t and len(t) <= 40 and "?" not in t and len(re.findall(r"[^\W\d_]+", t)) <= 6
                and not NOT_A_STYLE_RE.match(t) and not NOT_IN_A_STYLE_RE.search(t))


def looks_like_style(text):
    """'Schwarzbier', 'West Coast IPA', 'Vanilla Cream \u00b7 Nitro': yes. 'on tap on the good side', 'caught up': no."""
    t = (text or "").strip()
    return could_be_style(t) and bool((newbeer and newbeer.find_style(t)[0]) or STYLEISH_RE.search(t))


def set_style(b, text):
    """A beer's style - and its menu line too when that line leads with the old style ("Schwarzbier \u00b7 dark lager")."""
    old, new = (b.get("style") or "").strip(), style_case(text)
    b["style"] = new
    line = b.get("wall") or ""
    tail = line[len(old):] if old and line.lower().startswith(old.lower()) else None
    if tail is not None and tail.lstrip()[:1] in ("\u00b7", ""):
        b["wall"] = (new + tail) if tail.strip() else new
    return new


def set_wall_line(b, text):
    """A wall line as typed -> the menu line ("wall"). Returns the part of it that is the tagline.
    "Rice Lager \u00b7 crisp" is the whole line; "crisp & hoppy" is a tagline, and the menu line gets the style in front."""
    style = (b.get("style") or "").strip()
    if "\u00b7" in text or (style and text.lower().startswith(style.lower())):
        b["wall"] = text
        return (text[len(style):] if style and text.lower().startswith(style.lower()) else text.split("\u00b7", 1)[1]).strip(" \u00b7,-\u2014")
    b["wall"] = ("%s \u00b7 %s" % (style, text)) if style else text
    return text


def also_list(data):
    lst = data.get("also")
    if not isinstance(lst, list):
        lst = [dict(x) for x in ALSO_DEFAULT]
        data["also"] = lst
    return lst

# Oct 20 2026: every Also Pouring row is a CATEGORY (Frozen Drinks, Hard Kombucha); the line under it is what's
# pouring in that category right now. These are the words the crew actually uses for each category.
ALSO_ALIASES = {
    "frozen": "frozen", "frozens": "frozen", "frozen drink": "frozen", "frozen drinks": "frozen",
    "frozen cocktail": "frozen", "frozen cocktails": "frozen", "slushie": "frozen", "slushies": "frozen", "frozen machine": "frozen",
    "kombucha": "kombucha", "booch": "kombucha", "hard kombucha": "kombucha", "boochcraft": "kombucha",
    "seltzer": "seltzer", "hard seltzer": "seltzer", "seltzers": "seltzer",
    "italian soda": "italian soda", "hard italian soda": "italian soda", "bravazzi": "italian soda",
    "draft cocktail": "draft cocktail", "cocktail on draft": "draft cocktail", "craftwell": "draft cocktail",
    "dry cider": "dry cider", "seasonal cider": "seasonal cider", "wine": "wine",
    "hot cocktails": "hot cocktails", "hot cocktail": "hot cocktails", "hot drinks": "hot cocktails", "hot drink": "hot cocktails",
}
NO_FLAVOR = "ask your bartender"

# Dec 3 2026: Jules posted "New NA Kombucha on tap in the usual spot" and nothing here could take it - the only
# kombucha row was Hard Kombucha, and the pinned how-to's wording ("kombucha is now ...") would have written the
# N/A one over it. A row marked "na": true is a non-alcoholic pour. It is not drawn on the wall (the panel's foot
# says "NA options too"); tools/menu_build.py puts what's under it on the phone menu's N/A & Soft Drinks line of the
# same name. It answers ONLY to words that say N/A, and words that say N/A reach ONLY these rows - so plain
# "kombucha" still means the hard one and "na kombucha is now ..." can never land on it.
NA_RE = re.compile(r"(?<![a-z0-9])(?:n\s*/\s*a|na|non[\s-]?alc(?:oholic)?|zero[\s-]?proof|alcohol[\s-]?free)(?![a-z0-9])", re.I)

def says_na(text):
    return bool(NA_RE.search(text or ""))

def na_core(text):
    """'N/A Kombucha' -> 'Kombucha', 'the na booch' -> 'the booch': the words without the N/A."""
    return re.sub(r"\s+", " ", NA_RE.sub(" ", text or "")).strip()

def where_it_shows(row):
    return "the phone menu's N/A list" if row.get("na") else "the Also Pouring panel"

def _flavors(it):
    sub = (it.get("sub") or "").strip()
    return [] if not sub or sub.lower() == NO_FLAVOR else [f.strip() for f in sub.split("\u00b7") if f.strip()]

def match_also(name, lst):
    if not norm(name): return None
    na = says_na(name)                       # N/A words pick among the N/A rows, anything else among the rest
    said = na_core(name) if na else (name or "")
    said = re.sub(r"^(?:the|our|new)\s+", "", said.strip(), flags=re.I)
    q = norm(said)
    if not q: return None
    key = norm(ALSO_ALIASES.get(said.strip().lower(), ""))
    for it in lst:
        if bool(it.get("na")) != na:
            continue
        n = norm(na_core(it.get("name", "")) if na else it.get("name", ""))
        if q == n or q in n or n in q or (key and key in n):
            return it
    return None

def match_flavor(name, lst):
    """'transfusion' -> (the Frozen Drinks row, 'Transfusion') when it is one of the things listed under a category.
    Also 'seasonal pumpkin' -> (Seasonal Cider, '2 Towns Pumpkin'): a category word plus a word from its flavour."""
    q = norm(name)
    if len(q) < 4: return None, None
    for it in lst:
        for f in _flavors(it):
            if norm(f) == q or (len(q) >= 5 and q in norm(f)):
                return it, f
    # "86 seasonal pumpkin": a DISTINCT category word (seasonal / frozen / italian - not cider or hard) plus a word only that
    # row's flavour has. Words two rows share ("towns" in both ciders) never decide it.
    GENERIC = {"cider", "hard", "drink", "drinks", "draft", "soda", "wine", "cocktail", "cocktails"}
    words = [w for w in re.findall(r"[a-z]+", (name or "").lower()) if len(w) >= 4]
    for it in lst:
        cat = set(re.findall(r"[a-z]+", it.get("name", "").lower())) - GENERIC
        if not cat & set(words): continue
        others = set()
        for o in lst:
            if o is not it:
                for f in _flavors(o): others |= set(re.findall(r"[a-z]+", f.lower()))
        for f in _flavors(it):
            fw = set(re.findall(r"[a-z]+", f.lower())) - others
            if any(w in fw for w in words if w not in cat):
                return it, f
    return None, None

def set_flavors(it, flavors):
    it["sub"] = " \u00b7 ".join(flavors) if flavors else NO_FLAVOR

# Dec 3 2026: "86 fireside cider" takes one drink off its row and "86 hot cocktails" empties the row, but nothing here
# could put them back. "fireside cider is back" fell through to the register, which answered "already in stock" while
# the wall and the phone menu still left the drink off. A row now remembers what was 86'd from it:
#   "off"   the drinks taken off one at a time (newest first)
#   "order" how the full line read before the first of them went, so a drink returns to its own place
#   "held"  the line as it read when the whole row was 86'd
# "<drink> is back" and "<row> is back" restore from those. The wall and the phone menu never read these keys, and
# they are gone again once everything is back. Writing a row's line outright ("hot cocktails is now ...") clears them.
#
# Dec 22 2026: the bar ran out of the seasonal cider. "86 seasonal cider please" got a tick and the row stayed on the
# wall with "ask your bartender" under it; so did "86 the seasonal cider completely off the board"; then the bartender
# tried "86 ask your bartender". 86 means gone. A row with nothing left under it after an 86 is marked
#   "out"   true: the wall and the phone menu do not draw the row. It keeps its place, its price and its "held" line.
# and is drawn again when it, or a drink of its own, is back, or when someone says what is on now. "ask your bartender"
# is left for a row that was added with nothing under it.
# Coming back must not be a second dead end: "seasonal cider is back", "add seasonal cider" and "seasonal cider to also
# pouring $9" all return a row that is off, reading what it read when it left (bring_back). And because a wrong guess
# now takes a row off the wall, words that fit two rows ("86 cider" with both ciders on, "cider is back" with both off)
# are asked about instead of landing on the first one in the list (rows_meant).
def take_off(row, flavor):
    have = _flavors(row)
    if not row.get("off"):
        row["order"] = list(have)
    row["off"] = ([flavor] + [x for x in row.get("off") or [] if norm(x) != norm(flavor)])[:8]
    set_flavors(row, [f for f in have if f != flavor])

def match_off(name, lst):
    """'fireside' -> (the Hot Cocktails row, 'Fireside Cider') when that drink was 86'd from that row."""
    q = norm(name)
    if len(q) < 4: return None, None
    for it in lst:
        for f in it.get("off") or []:
            if norm(f) == q or (len(q) >= 5 and q in norm(f)):
                return it, f
    return None, None

def put_back(row, flavor):
    have = _flavors(row)
    if norm(flavor) not in [norm(f) for f in have]:
        have.append(flavor)
    order = [norm(x) for x in row.get("order") or []]
    have.sort(key=lambda f: order.index(norm(f)) if norm(f) in order else len(order))    # stable: a newcomer keeps its place at the end
    set_flavors(row, have)
    row["off"] = [x for x in row.get("off") or [] if norm(x) != norm(flavor)]
    if not row["off"]:
        row.pop("off", None); row.pop("order", None)

def held_row(name, lst):
    """The row these words mean, if it was 86'd whole and still shows nothing."""
    side = match_also(name, lst)
    return side if side is not None and side.get("held") and not _flavors(side) else None

def rows_meant(name, lst):
    """Every row these words could mean: one when a row is named outright ("dry cider"), both ciders for "cider".

    match_also() takes the first row that fits. That was harmless while an 86 only blanked a row's line; now that it
    takes the row off the wall, "86 cider" with two cider rows on has to ask, and "cider is back" has to mean the one
    that is off."""
    hits = [x for x in lst if match_also(name, [x]) is x]
    said = na_core(name) if says_na(name) else (name or "")
    q = norm(re.sub(r"^(?:the|our|new)\s+", "", said.strip(), flags=re.I))
    exact = [x for x in hits if norm(na_core(x.get("name", "")) if x.get("na") else x.get("name", "")) == q]
    return exact[:1] or hits

def off_rows(name, lst):
    """The rows these words could mean that are off the board."""
    return [x for x in rows_meant(name, lst) if x.get("out")]

def bring_back(row):
    """A row that is off the board goes back on, reading what it read when it left: its "held" line if the row was
    86'd whole, or the last drink 86'd from it if that is how it emptied. Returns how: "held", "last" or "bare"."""
    how = "bare"
    if not _flavors(row):
        if row.get("held"):
            row["sub"] = row["held"]; how = "held"
        elif row.get("off"):
            put_back(row, row["off"][0]); how = "last"
    row.pop("held", None); row.pop("out", None)
    return how

def forget_off(row):
    for k in ("off", "order", "held", "out"):
        row.pop(k, None)

GUEST_RE    = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:is\s+(?:a\s+|our\s+)?guest\s+tap|guest\s+tap\s*[:=]?\s*(?P<state>on|yes|off|no)?|sash\s*[:=]\s*(?P<sash>.{2,24}?))[.!]?\s*$", re.I)
ADJUNCT_RE = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:contains|has|allergens?\s*[:=])\s*(?P<what>(?:lactose|wheat|gluten|nuts?|peanuts?|tree\s+nuts?|dairy|honey|coconut|none|nothing)(?:\s*(?:,|and|&|·)\s*(?:lactose|wheat|gluten|nuts?|peanuts?|tree\s+nuts?|dairy|honey|coconut))*)[.!]?\s*$", re.I)
PRICE_RE   = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:is\s+now|now|is|=|->|to)\s+\$\s*(?P<price>\d+(?:\.\d{1,2})?)(?:\s*(?:a\s+)?(?:pint|pints))?[.!]?\s*$", re.I)
ABV_RE     = re.compile(r"^(?:the\s+)?(?P<item>.{2,48}?)\s+(?:is\s+(?:now\s+)?|abv\s*(?:is|=|:)?\s*)(?P<abv>\d{1,2}(?:\.\d)?)\s*%(?:\s*abv)?[.!]?\s*$", re.I)

# Dec 21 2026: Paige set Grandma's Pumpkin Pie to $5 and $3 at the register, then told Computa three ways in three
# minutes, and none was understood:
#   "grandmas pumpkin pie is now $5 and $3 for 10oz"                  -> answered with how to change a beer's style
#   "the price of pumpkin Is now $5 for pint and $3 for 10oz"         -> "price of pumpkin isn't on the tap list ... logged for Colby"
#   "Grandmas Pumpkin Pie price is now $5 for pint and $3 for 10oz"   -> the style answer again
# PRICE_RE and PRICE10_RE each read one price said one way. read_prices() reads a line that carries a pint price, a
# 10oz price or both, with the labels before the numbers or after them, and price_item() takes "the price of" and
# "price" off the name so "price of pumpkin" is the pumpkin.
MONEY_RE = re.compile(r"\$\s*(\d{1,3}(?:\.\d{1,2})?)")
_TEN_W   = r"(?:10\s*-?\s*(?:oz|ounces?)\b\.?|ten\s*-?\s*(?:oz|ounces?)\b)"
_PINT_W  = r"(?:pints?\b|16\s*-?\s*(?:oz|ounces?)\b\.?)"
_IS_W    = r"(?:(?:is|are)\s+now|is|are|now|=|:|->|to|at|for)"
# what may stand between two prices, or after the last one: labels and joining words, nothing else
PRICE_FILL_RE = re.compile(r"^(?:\s|,|;|/|&|\u00b7|\.|!|-|\band\b|\bfor\b|\ba\b|\ban\b|\bthe\b|\bper\b|\beach\b|\bpours?\b|\bprices?\b"
                           r"|\bis\b|\bare\b|\bnow\b|\bto\b|\bat\b|=|:|->|\bplease\b|\bpls\b|\bthanks?\b|\bthank\s+you\b|\bthx\b"
                           r"|%s|%s)*$" % (_TEN_W, _PINT_W), re.I)
# the words that say a price is being set: "is now", "are", "to", "=" ... ("for $6" and "at $86" are people talking)
_SET_W   = r"(?:(?:is|are)\s+now|is|are|now|=|:|->|to)(?:\s+at)?"


def price_item(text):
    """'the price of pumpkin' / 'Grandmas Pumpkin Pie price' / 'set the pumpkin' -> the beer the price is for."""
    t = (text or "").strip(" .,-:")
    t = re.sub(r"^(?:(?:please|can\s+you|could\s+you)\s+)?(?:(?:set|change|update|make|put|mark|drop|lower|raise|bump|move)\s+)?"
               r"(?:the\s+)?(?:new\s+)?(?:(?:price|prices|pricing|cost)\s+(?:of|for|on)\s+)?(?:(?:a|an|the|our)\s+)?", "", t, flags=re.I)
    t = re.sub(r"(?:'s|\u2019s)?\s+(?:price|prices|pricing|cost|costs)\s*$", "", t, flags=re.I)
    return t.strip(" .,-:")


def read_prices(line):
    """('grandmas pumpkin pie', 5.0, 3.0) for a line that sets a pint price, a 10oz price, or both; the one that was not
    given is None. None = not such a line, or not one that can be read with confidence (then nothing is changed)."""
    if newbeer and newbeer.NEW_RE.search(line):
        return None                                    # a new beer comes with its prices; that line is not ours
    amts = list(MONEY_RE.finditer(line))
    if not 1 <= len(amts) <= 2:
        return None
    head, tail = line[:amts[0].start()], line[amts[-1].end():]
    mid = line[amts[0].end():amts[1].start()] if len(amts) == 2 else ""
    if not PRICE_FILL_RE.match(mid) or not PRICE_FILL_RE.match(tail):
        return None
    # the labels sit before the numbers ("10oz $3 and pint $5") or after them ("$5 a pint and $3 for 10oz")
    before = re.compile(r"(%s|%s)\s*(?:pours?|prices?)?\s*%s?\s*$" % (_TEN_W, _PINT_W, _IS_W), re.I)
    after = re.compile(r"\s*(?:(?:/|per|for|a|an|the|each)\s*)*(%s|%s)" % (_TEN_W, _PINT_W), re.I)
    lead = before.search(head)
    labels = []
    for k, m in enumerate(amts):
        w = (before.search(line[(amts[k - 1].end() if k else 0):m.start()]) if lead else
             after.match(line[m.end():(amts[k + 1].start() if k + 1 < len(amts) else len(line))]))
        labels.append(None if not w else ("ten" if re.match(_TEN_W, w.group(1), re.I) else "pint"))
    name = head[:lead.start()] if lead else head
    said_is = re.search(r"(?:^|\s)%s\s*$" % _SET_W, name, re.I)
    name = price_item(re.sub(r"(?:(?:^|\s+)%s)+\s*$" % _IS_W, "", name.strip(), flags=re.I))
    if not 2 <= len(name) <= 48:
        return None
    vals = [float(m.group(1)) for m in amts]
    if len(vals) == 1:
        if not (said_is or lead or labels[0]):
            return None                                # "... $5" with nothing that says it is a price being set
        return (name, None, vals[0]) if labels[0] == "ten" else (name, vals[0], None)
    if not (said_is or lead or all(labels)):
        return None
    a, b = labels
    if a == b and a is not None:
        return None                                    # two pint prices, or two 10oz prices: not ours to guess
    if a == "ten" or b == "pint":
        return name, vals[1], vals[0]
    if b == "ten" or a == "pint":
        return name, vals[0], vals[1]
    if vals[0] == vals[1]:
        return None
    return name, max(vals), min(vals)                  # "$5 and $3": the 10oz is the smaller one
FRESHKEG_RE= re.compile(r"^(?:a\s+)?(?:fresh|new)\s+keg\s+(?:of\s+)?(?:the\s+)?(?P<item>.{2,48}?)(?:\s+(?:is\s+)?(?:on|tapped|up|pouring))?[.!]?\s*$", re.I)
# hours: "late night tonight" / "open til midnight on 11/25" / "closed tomorrow" / "closed on 2026-12-25" / "normal hours tonight"
WHEN = r"(?P<when>tonight|today|tomorrow|(?:on\s+)?(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?))"
LATE_RE    = re.compile(r"^(?:late\s+night|open\s+(?:till?|until|to)\s+(?:midnight|12|12\s*am))\s+" + WHEN + r"[.!]?\s*$", re.I)
CLOSED_RE  = re.compile(r"^closed\s+" + WHEN + r"[.!]?\s*$", re.I)
NORMAL_RE  = re.compile(r"^(?:normal|regular|usual)\s+hours\s+" + WHEN + r"[.!]?\s*$", re.I)
# "kakou wall is Golden Stout w/ coconut, coffee & pineapple" / "kakou note: coffee, pineapple and coconut"
WALL_RE    = re.compile(r"^(?:the\s+)?(?P<item>.{2,40}?)\s+(?:wall|board)(?:\s+line)?\s*(?:is|:|=|says|reads)\s+(?P<text>.{2,60}?)[.!]?\s*$", re.I)
NOTE_RE    = re.compile(r"^(?:the\s+)?(?P<item>.{2,40}?)\s+(?:menu\s+)?note\s*(?:is|:|=|says|reads)\s+(?P<text>.{2,90}?)[.!]?\s*$", re.I)
STATUS_RE  = re.compile(r"^(?:status|what'?s\s+(?:on|pouring)|tap\s+list|list)\b[?!.]*$", re.I)
ASKED_RE   = re.compile(r"\b(?:accurate|up\s+to\s+date|correct|status|what'?s\s+(?:on|pouring|low|left))\b", re.I)
LASTKEG_RE = re.compile(r"^(?:(?:put|mark|set|flag)\s+)?(?:the\s+)?(?P<item>.{2,48}?)\s+(?:is\s+)?(?:on\s+)?(?:its\s+)?"
                        r"(?:(?:last|final)\s+keg|almost\s+out|running\s+low|is\s+low|nearly\s+out)\b", re.I)
# "boochcraft is now kiwi citrus" - the "now" is required. Without it, every
# tank update in #brew-x-bar ("tank 3 is fermenting") would read as a flavor change.
FLAVOR_RE  = re.compile(r"^(?:the\s+)?(?P<item>.{2,32}?)\s+is\s+now\s+(?:a\s+)?(?P<flavor>.{2,40}?)"
                        r"(?:\s+(?:flavor|flavour))?[.!]?\s*$", re.I)
# Dec 18 2026: one bullet of Jules's weekend update - "Velvet Ninja (Schwarzbier) is now on tap on the good side" - was
# taken as a style change, and the TV read ON TAP ON THE GOOD SIDE under the beer. Where a beer is, or that it is
# pouring, is news. NEWS_RE stops those lines before they are a command at all (for a row of Also Pouring too);
# looks_like_style() is the second check, for beers only: "X is now Y" changes a style when Y reads like one.
NEWS_RE    = re.compile(r"^(?:on\s+(?:tap|draft|draught)|on\s+the\s+\w+\s+side|pouring|available|tapped|flowing|kegged|canned"
                        r"|in\s+the\s+(?:cooler|walk[\s-]?in|cellar|back|tank|brite|keg))\b", re.I)
STYLEISH_RE = re.compile(r"\b(?:ales?|lagers?|ipas?|stouts?|porters?|pils(?:e?ner)?s?|sours?|nitro|cream|wheat|wit|rye|bitter|mild|esb"
                         r"|\w*bier|\w*weizen|\w*bock|\w*wine|weisse|radler|shandy|mead|braggot|tripel|dubbel|quad|saison|gose"
                         r"|lambic|gueuze|k[o\u00f6]lsch|helles|dunkel|m[a\u00e4]rzen|cider|seltzer|kombucha)\b", re.I)
NOT_A_STYLE_RE = re.compile(r"^(?:on|in|at|up|off|out|over|down|by|for|from|with|to|here|there|now|not|no|also|still|just|so|very"
                            r"|really|the|our|my|your|his|her|their|this|that|what|back|done|gone|ready|live|available|pouring"
                            r"|tapped|flowing|moved|being|getting|going)\b", re.I)
NOT_IN_A_STYLE_RE = re.compile(r"\$|\b(?:pric\w*|taps?|lines?|kegs?|tanks?|side|handles?|buttons?|menu|wall|board|tv|pitchers?"
                               r"|crowlers?|growlers?|cans?|\d+\s*(?:oz|bbl))\b", re.I)
# "velvet ninja style: Schwarzbier" / "change the style of velvet ninja to a schwarzbier" - said outright, taken as typed
STYLE_RE   = re.compile(r"^(?:(?:update|change|set|switch|fix|correct|make)\s+)?(?:the\s+)?(?P<item>.{2,40}?)(?:'s|\u2019s)?\s+style\s*"
                        r"(?:is|:|=|to|->|should\s+(?:be|say|read))\s*(?:now\s+)?(?:an?\s+)?(?P<style>.{2,40}?)[.!]?\s*$"
                        r"|^(?:update|change|set|switch|fix|correct|make)\s+(?:the\s+)?style\s+(?:of|for|on)\s+(?:the\s+)?"
                        r"(?P<item2>.{2,40}?)\s+(?:to|as|=|->)\s+(?:an?\s+)?(?P<style2>.{2,40}?)[.!]?\s*$", re.I)
# "update Velvet Ninja to Schwarzbier" - what Jules typed to repair it, and it went in as the tagline. Only read as a
# style when the words after "to" are one (newbeer's list); anything else goes on to the other readers as before.
STYLE_TO_RE = re.compile(r"^(?:update|change|set|switch|fix|correct|make)\s+(?:the\s+)?(?P<item>.{2,40}?)\s+(?:to|as|into)\s+"
                         r"(?:(?:be|say|read|show)\s+)?(?:an?\s+)?(?P<style>.{2,40}?)[.!]?\s*$", re.I)
ADD_RE     = re.compile(r"\b(?:add|new|put|throw)\b\s+(?:on\s+|in\s+)?(?P<item>.{2,60}?)"
                        r"(?:\s+(?:to|on)\s+the\s+(?P<section>[\w \-]+?))?[.!]?\s*$", re.I)
PICK_RE    = re.compile(r"^(?:brewer'?s'?\s+pick|staff\s+pick|pick\s+of\s+the\s+(?:day|week))\s*(?:is|=|:|-)?\s*(?:the\s+)?(?P<item>.{2,48}?)[.!]?\s*$", re.I)
NOPICK_RE  = re.compile(r"^(?:no|clear|remove|kill)\s+(?:the\s+)?(?:brewer'?s'?|staff)\s+pick\b", re.I)
REPORT_RE  = re.compile(r"^(?:the\s+)?(?:board|tv|menu|wall|screen)?\s*(?:for\s+)?(?P<item>.{2,40}?)?\s*(?:still\s+)?(?:says|shows|reads|is\s+showing|is\s+still\s+showing|is\s+wrong|looks\s+wrong|isn'?t\s+right|is\s+off)\b", re.I)
NOBTN_RE   = re.compile(r"\bno\s+button\s+for\s+(?:the\s+)?(?P<item>.{2,48}?)"
                        r"(?:\s+(?:as\s+of\s+now|right\s+now|yet|currently|atm))?[.!]?\s*$", re.I)
# medals - the tiers Colby set (Sept 2026): judged, top-three-per-category comps earn the
# plaque on the tank + a line on the menu (show "wall"); an older medal for the same beer
# keeps the menu line (show "menu"); points-based comps like DIBC are the record only
# (show "site") - never the wall, never the menu. The board drops a wall medal to the
# menu by itself two seasons after it was won.
#   "nutorious medal: US Open gold 2026"  /  "nutorious won gold at the state fair 2026"
#   "take the bronze off nutorious wall"  /  "put the bronze back on nutorious wall"
MEDAL_COMPS = {   # what people type -> (key beers.json stores, earns the wall?)
    "us open": ("US Open", True), "u.s. open": ("US Open", True), "usopen": ("US Open", True),
    "us open beer championship": ("US Open", True),
    "state fair": ("State Fair", True), "colorado state fair": ("State Fair", True),
    "gabf": ("GABF", True), "great american beer festival": ("GABF", True),
    "world beer cup": ("World Beer Cup", True), "wbc": ("World Beer Cup", True),
    "brewers cup": ("Brewers Cup", True), "colorado brewers cup": ("Brewers Cup", True),
    "dibc": ("DIBC", False), "denver international": ("DIBC", False),
    "denver international beer competition": ("DIBC", False),
}
_COMPS = "|".join(re.escape(k) for k in sorted(MEDAL_COMPS, key=len, reverse=True))
_LEVEL = r"gold|silver|bronze"
_YEAR  = r"(?:19|20)\d{2}"
MEDAL_RE = re.compile(
    r"^(?:the\s+)?(?P<item>.{2,40}?)\s+(?:medal|medals|won|took|got)\s*(?:is|:|=|-|a|the)?\s*"
    r"(?:(?P<comp1>" + _COMPS + r")\s+(?P<level1>" + _LEVEL + r")"
    r"|(?P<level2>" + _LEVEL + r")\s+(?:medal\s+)?(?:at|in|from)?\s*(?:the\s+)?(?P<comp2>" + _COMPS + r"))"
    r"(?:\s+(?:medal\s+)?(?:in\s+|for\s+)?'?(?P<year>" + _YEAR + r"|\d{2}))?[.!]?\s*$", re.I)
OFFWALL_RE = re.compile(
    r"^(?:take|remove|drop|pull|clear)\s+(?:the\s+)?(?P<level>" + _LEVEL + r"|medal|medals|plaque)\s+"
    r"(?:off|from)\s+(?:of\s+)?(?:the\s+)?(?P<item>.{2,40}?)(?:'s|’s)?"
    r"(?:\s+(?:wall|board|tank|plaque))?[.!]?\s*$", re.I)
ONWALL_RE = re.compile(
    r"^(?:put|move|hang)\s+(?:the\s+)?(?P<level>" + _LEVEL + r")\s+(?:back\s+)?(?:on|onto)\s+(?:the\s+)?"
    r"(?P<item>.{2,40}?)(?:'s|’s)?\s+(?:wall|board|tank|plaque)[.!]?\s*$", re.I)
IGNORE = re.compile(r"\b(sink|toilet|restroom|tab|tabs|register|wifi|thermostat|"
                    r"ice machine|dishwasher|shot glass(?:es)?|light bulb)\b", re.I)


NEWBEER_TRIGGER = re.compile(r"^\s*(?:computa+h?\s*[,!:]?\s*)?(?:add(?:ing)?\s+(?:a\s+)?)?(?:new\s+beer|new\s+tap|just\s+tapped|now\s+pouring|on\s+tap\s+now)\b", re.I)

# Messages sent through the Claude Slack app arrive with " *Sent using* <@U…|Claude>" on the end of the text
# (inline, not on its own line). It broke every end-anchored command on Sept 30 2026; strip it before parsing.
SENT_USING_RE = re.compile(r"\s*\*?Sent using\*?\s*<@U[A-Z0-9]+(?:\|[^>]*)?>\s*$", re.I)

WOKE_RE = re.compile(r"^\s*(?:<@U[A-Z0-9]+(?:\|[^>]*)?>|%s\b)[\s,!:.\-]*" % WAKE, re.I)

def parse(text):
    """First command in the message (kept for callers that want one)."""
    cmds = parse_all(text)
    return cmds[0] if cmds else None


def mentioned(text):
    return bool(WOKE_RE.match(SENT_USING_RE.sub("", text or "").strip()))


def parse_all(text):
    """Every command in the message, one per line. Oct 13 2026: Jules posted nine tank levels in one
    @Computa message and nothing happened - the old guard dropped any message over 220 chars and the
    line loop returned after the first hit. Now each line is judged on its own; a message that reads
    like an announcement (backticks) is still ignored, as is any single line over 220 chars."""
    body = SENT_USING_RE.sub("", text or "").strip()
    if "`" in body or len(body) > 2000:
        return []
    _w = WOKE_RE.match(body)                 # Oct 25 2026: "@Computa New beer: ..." never reached the new-beer reader
    _nbody = body[_w.end():].strip() if _w else body
    _nbody = re.sub(r"^\s*add(?:ing)?\s+(?:a\s+)?(?=new\s+beer)", "", _nbody, flags=re.I)
    if newbeer and NEWBEER_TRIGGER.match(_nbody):
        body = _nbody
        nb = newbeer.parse_new_beer(body)
        if nb and nb.get("name"):
            return [("newbeer", nb, body)]   # handle() turns this into a restore if the name is already known
    # "@Computa 86 chela" arrives as "<@U0C2GMAT8CD> 86 chela" - the mention is the wake word
    woke = WOKE_RE.match(body)
    if woke:
        body = body[woke.end():].strip()
    out = []
    for line in [l.strip() for l in body.split("\n") if l.strip()]:
        if len(line) > 220 or IGNORE.search(line):
            continue
        c = parse_line(line, woke)
        if c:
            out.append(c)
            if c[0] in ("status", "nopick", "report"):
                break
    return out


def parse_line(line, woke):
    if True:
        if STATUS_RE.search(line) or (woke and ASKED_RE.search(line)):
            return "status", "", None
        if re.match(r"^(?:sync|read|pull|check)\s+(?:the\s+)?(?:cellar|sheet|greg'?s?\s+sheet|inventory(?:\s+sheet)?|levels)\b|^levels\s+from\s+(?:the\s+)?sheet\b", line, re.I):
            return "cellar", "", None
        if NOPICK_RE.search(line):
            return "nopick", "", None
        # "the board says nutorious is wrong" is a report, not a wall line for a beer called "the"
        if REPORT_RE.search(line) and re.match(r"^(?:the\s+)?(?:board|tv|menu|wall|screen)\b", line, re.I):
            return "report", line, None
        # medals go before the generic patterns: "put the bronze back on nutorious wall"
        # would otherwise read as "back on", and "nutorious medal: ..." as a note
        m = ONWALL_RE.search(line)
        if m:
            return "onwall", m.group("item").strip(" .,-"), m.group("level").lower()
        m = OFFWALL_RE.search(line)
        if m:
            return "offwall", m.group("item").strip(" .,-"), m.group("level").lower()
        m = MEDAL_RE.search(line)
        if m:
            comp = (m.group("comp1") or m.group("comp2")).lower()
            level = (m.group("level1") or m.group("level2")).lower()
            year = m.group("year")
            if year and len(year) == 2:
                year = "20" + year
            return "medal", m.group("item").strip(" .,-"), (comp, level, int(year) if year else None)
        for rx, act in ((WALL_RE, "wall"), (NOTE_RE, "note")):
            m = rx.search(line)
            if m:
                return act, m.group("item").strip(" .,-"), m.group("text").strip()
        for rx, act in ((LATE_RE, "late"), (CLOSED_RE, "closed"), (NORMAL_RE, "normalhours")):
            m = rx.search(line)
            if m:
                return act, when_to_date(m.group("when")), None
        m = REPORT_RE.search(line)
        if m and not NOLASTKEG_RE.search(line):
            return "report", line, None
        m = NOLASTKEG_RE.search(line)
        if m:
            return "nolastkeg", (m.group("item") or m.group("item2") or m.group("item3") or m.group("item4")).strip(" .,-"), None
        m = PICK_RE.search(line)
        if m:
            return "pick", m.group("item").strip(" .,-"), None
        m = PRICE10_RE.search(line)
        if m:
            return "price10", price_item(m.group("item")), float(m.group("price"))
        m = GUEST_RE.search(line)
        if m:
            st = (m.group("state") or "").lower(); sash = (m.group("sash") or "").strip()
            if sash: return "sash", m.group("item").strip(" .,-"), (None if sash.lower() in ("off", "none", "clear") else sash)
            return "sash", m.group("item").strip(" .,-"), (None if st in ("off", "no") else "guest tap")
        m = NA_NEW_RE.search(line)
        if m:
            what = (m.group("what") or "").strip(" .,-")
            return ("flavor", "na kombucha", what) if what else ("na_ask", "na kombucha", None)
        m = ALSO_RM_RE.search(line)
        if m:
            return "also_rm", (m.group("item") or m.group("item2") or "").strip(" .,-"), None
        m = ALSO_ADD_RE.search(line)
        if m:
            return "also_add", m.group("item").strip(" .,-"), {"sub": (m.group("sub") or "").strip(" .,-"), "price": m.group("price")}
        m = ALSO_RM_ROW_RE.search(line)
        if m:
            return "also_rm_row", m.group("item").strip(" .,-"), None
        m = CAT_FLAVOR_RE.search(line)
        if m and (ALSO_ALIASES.get(m.group("cat").strip().lower()) or re.search(r"cider|wine|cocktail|kombucha|booch|seltzer|soda|frozen|slush", m.group("cat"), re.I)):
            return "flavor", m.group("cat").strip(" .,-"), m.group("flavor").strip(" .,-")
        m = REPL_FROM_RE.search(line)
        if m:
            return "flavor", m.group("cat").strip(" .,-"), m.group("new").strip(" .,-")
        m = REPLACES_RE.search(line)
        if m and not re.match(r"^\s*(?:can|please|replace|swap)\b", line, re.I):
            return "also_flavor_swap", m.group("old").strip(" .,-"), m.group("new").strip(" .,-")
        m = ALSO_REPLACE_RE.search(line)
        if m:
            return "also_replace", m.group("old").strip(" .,-"), {"new": m.group("new").strip(" .,-"), "sub": (m.group("sub") or "").strip(" .,-"), "price": m.group("price")}
        m = ALSO_FLAVOR_ADD_RE.search(line)
        if m and (ALSO_ALIASES.get(m.group("cat").strip().lower()) or re.search(r"cider|wine|cocktail|kombucha|seltzer|soda|frozen", m.group("cat"), re.I)):
            return "also_flavor_add", m.group("cat").strip(" .,-"), m.group("flavor").strip(" .,-")
        m = ADJUNCT_RE.search(line)
        if m:
            return "adjunct", m.group("item").strip(" .,-"), m.group("what").strip(" .,-")
        m = PRICE_RE.search(line)
        if m:
            return "price", price_item(m.group("item")), float(m.group("price"))
        got = read_prices(line)
        if got:
            return "prices", got[0], (got[1], got[2])
        m = ABV_RE.search(line)
        if m:
            return "abv", m.group("item").strip(" .,-"), float(m.group("abv"))
        m = FRESHKEG_RE.search(line)
        if m:
            return "back", m.group("item").strip(" .,-"), line
        for rx, act in ((NOBTN_RE, "needs_button"), (REMOVE_RE, "remove"),
                        (KICKED_RE, "remove"), (BACK_RE, "back"), (LASTKEG_RE, "lastkeg")):
            m = rx.search(line)
            if m:
                if act == "back" and not woke and chatter_tail(line[m.end():]):
                    continue   # "Transfusion cider is back in stock for a very short time so I grabbed..." is talk, not a command
                # "back" carries its own line so a multi-line batch reads each beer's level from its line
                item = re.sub(r"^(?:re[- ]?add|add|put|bring)\s+", "", m.group("item").strip(" .,-"), flags=re.I)   # "add kakou back on"
                return act, item.strip(" .,-"), (line if act == "back" else None)
        m = STYLE_RE.search(line)
        if m and could_be_style(m.group("style") or m.group("style2")):
            return "style", (m.group("item") or m.group("item2")).strip(" .,-"), (m.group("style") or m.group("style2")).strip(" .,-")
        m = STYLE_TO_RE.search(line)
        if (m and newbeer and newbeer.find_style(m.group("style"))[0] and looks_like_style(m.group("style"))
                and not re.search(r"\b(?:wall|board|line|note|tag\s*line|menu|price|abv|sash|level|tank|keg|button)\b", m.group("item"), re.I)):
            return "flavor", m.group("item").strip(" .,-"), m.group("style").strip(" .,-")
        m = FLAVOR_RE.search(line)
        if m and NEWS_RE.match(m.group("flavor").strip()):
            return None          # "X is now on tap on the good side": where a beer is, not what it is
        if m and "$" in m.group("flavor"):
            return "price_ask", price_item(m.group("item")), None      # money that read_prices() could not place: never a style
        if m and not re.search(r"\b(back|kicked|out|low|fixed|broken)\b", m.group("flavor"), re.I):
            return "flavor", m.group("item").strip(" .,-"), m.group("flavor").strip(" .,-")
        m = ADD_RE.search(line)
        if m and (woke or re.match(r"^\s*(?:re[- ]?add|add|put)\b", line, re.I)):
            item = re.sub(r"\s+back(?:\s+on|\s+up)?\s*$", "", m.group("item").strip(" .,-"), flags=re.I).strip(" .,-")
            return "add", item, {"section": (m.group("section") or "").strip() or None, "line": line, "woke": bool(woke)}
    return None


def chatter_tail(tail):
    """What follows "X is back (on)" on the same line. A level, a short aside or nothing = a command;
    a sentence that keeps going = someone talking about a beer, not to Computa."""
    t = (tail or "").strip()
    if not t or t[0] in ",;:-(!." or LEVEL_RE.search(t):
        return False
    if re.match(r"^(?:on\s+)?(?:tap|tonight|today|now|again|this\s+(?:morning|afternoon|evening))\b[.!]?\s*$", t, re.I):
        return False
    return len(t.split()) > 2


def when_to_date(w):
    """'tonight' -> today's date (Denver), 'tomorrow', '11/25', '2026-11-25' -> YYYY-MM-DD."""
    import datetime as _dt
    w = re.sub(r"^on\s+", "", w.strip().lower())
    try:
        from zoneinfo import ZoneInfo
        today = _dt.datetime.now(ZoneInfo("America/Denver")).date()
    except Exception:
        today = _dt.date.today()
    if w in ("tonight", "today"):
        return today.isoformat()
    if w == "tomorrow":
        return (today + _dt.timedelta(days=1)).isoformat()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", w)
    if m:
        return w
    m = re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$", w)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        if y < 100: y += 2000
        d = _dt.date(y, int(m.group(1)), int(m.group(2)))
        if not m.group(3) and d < today:            # "12/31" said in January means next year's
            d = d.replace(year=y + 1)
        return d.isoformat()
    return today.isoformat()


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


BBL_OZ = 3968                       # one barrel in ounces
# A level the way people type it: "9.3bbl", "6 bbl in a 10bbl", ".5bbl", and the keg sizes "1/2bbl", "half barrel".
# Nov 17 2026: "1/2bbl in a 1/2bbl" read as 2 barrels (the digit after the slash), which drew a fresh half-barrel
# keg of Plattmosphere as a 20 BBL tank running low. A number now has to start where a number starts.
_BBL_NUM  = r"(?:\d+\s*/\s*\d+|\d+(?:\.\d+)?|\.\d+|half(?:\s+an?)?|a\s+half)"
_BBL_UNIT = r"\s*-?\s*(?:bbls?|barrels?)\b"
LEVEL_RE = re.compile(r"(?<![\w/.$])(" + _BBL_NUM + r")" + _BBL_UNIT +
                      r"(?:\s+(?:in|of|out\s+of)\s+(?:an?\s+|the\s+)?(" + _BBL_NUM + r")" + _BBL_UNIT + r")?", re.I)
WALL_VESSELS = ("1/2 BBL", "10 BBL", "20 BBL")      # the sizes the wall can draw

def _bbl(s):
    """'1/2' -> 0.5, 'half' -> 0.5, '.5' -> 0.5, '9.3' -> 9.3; None if it isn't a number of barrels."""
    s = (s or "").strip().lower()
    try:
        if "half" in s:
            return 0.5
        if "/" in s:
            a, b = [float(x) for x in s.split("/")]
            return a / b if b else None
        return float(s)
    except Exception:
        return None

def read_level(text, beer):
    """'9.3bbl in a 10bbl tank' -> remainingOz 36902, vessel tank10; '1/2bbl in a 1/2bbl' -> a full half-barrel keg.
    Returns a reply fragment, or '' if the message says nothing about level."""
    m = LEVEL_RE.search(text or "")
    if not m:
        return ""
    have = _bbl(m.group(1))
    if have is None or have < 0 or have > 60:
        return ""
    size = _bbl(m.group(2)) if m.group(2) else None
    label, guessed = None, ""
    if size:
        label = "1/2 BBL" if abs(size - 0.5) < 0.01 else ("%d BBL" % round(size) if abs(size - round(size)) < 0.01 else None)
    elif have <= 0.5:
        label = "1/2 BBL"
    else:
        # no size given and more beer than the vessel on the wall can hold ("plattmo is back on, 18bbl" while the
        # wall still has it on a half-barrel keg): it has moved to a tank. Draw the smallest tank that fits and say so.
        cap_now = dict(VESSELS.values()).get(beer.get("vessel"))
        if cap_now and have * BBL_OZ > cap_now:
            label = "10 BBL" if have <= 10 else ("20 BBL" if have <= 20 else None)
            if label == "10 BBL":      # 20 is the only place more than 10 fits; under that it could be either
                guessed = "\n:information_source: Drawn as a 10 BBL tank - say _\"%s is back on, %g bbl in a 20bbl\"_ if it's in a big one." % (beer.get("name", "it"), have)
    if label in WALL_VESSELS:
        beer["vessel"], cap = VESSELS[label]
        beer["vesselLabel"] = label
        have = min(have, cap / float(BBL_OZ))          # a vessel can't hold more than its size
    beer["remainingOz"] = int(have * BBL_OZ)
    beer["levelAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return " Tank set to %s bbl.%s" % (("%.2f" % have).rstrip("0").rstrip(".") if have < 1 else "%.1f" % have, guessed)


# The 10oz price that goes with a pint price. The wall is the source: whatever the other beers at that pint price
# charge for a 10oz today. TEN_OZ is the fallback for a pint price nothing on the wall has right now.
TEN_OZ = {6.5: 4.75, 7.5: 5.5, 8.0: 6.0, 8.5: 6.25, 9.0: 6.5}        # the ladder as of Nov 12 2026

def ten_oz_for(beer, beers):
    """The 10oz price this beer should carry today, or None when there is nothing to go on."""
    try:
        pint = round(float(beer.get("price")), 2)
    except Exception:
        return None
    peers = []
    for b in beers:
        try:
            if b is not beer and b.get("price10") and not b.get("tenOzOnly") and abs(float(b.get("price", 0)) - pint) < 0.005:
                peers.append(round(float(b["price10"]), 2))
        except Exception:
            pass
    if peers:
        return max(sorted(set(peers)), key=peers.count)
    return TEN_OZ.get(pint)

def fresh_keg(beer, said_level):
    """A beer that kicked and comes back with no level given: if it pours from a keg, it is a new, full keg, and
    it is no longer on its 'last keg'. (A tank keeps its old number until someone gives a level or the sheet does.)"""
    if said_level:
        return
    if beer.get("sash") == "last keg":
        beer.pop("sash", None)
    if beer.get("vessel") == "keg-half":
        beer["remainingOz"] = VESSELS["1/2 BBL"][1]
        beer["levelAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

def refresh_ten_oz(beer, beers):
    """A beer coming back keeps everything it had, except a 10oz price the ladder moved past while it was off.
    (Nov 2026: Plattmosphere and Half Acre Waybird both came back a dollar under the register.)
    Returns the line to add to the reply, or ''."""
    want, have = ten_oz_for(beer, beers), beer.get("price10")
    try:
        if want and have and abs(float(have) - want) > 0.005:
            beer["price10"] = want
            return ("\n:moneybag: 10oz set to $%.2f to match the other $%.2f pints - it was $%.2f when it came off."
                    % (want, float(beer["price"]), float(have)))
    except Exception:
        pass
    return ""


import difflib

def _aka(b):
    """What the crew calls a beer when it isn't the name on the wall - beers.json  "aka": ["Coffee Porter"].
    Nov 20 2026: the wall says Platt Park Porter, the brewers say coffee porter, and "86 coffee porter" found nothing."""
    aka = b.get("aka")
    if not isinstance(aka, (list, tuple)):
        return []
    return [norm(a) for a in aka if isinstance(a, str) and norm(a)]

# Dec 31 2026: "86 pistachio 4 packs" is about the fridge, not the tap - it goes to the register, never to a tank.
TO_GO_RE = re.compile(r"\b(?:\d+|four|six)\s*-?\s*p(?:ac)?ks?\b", re.I)

def match_beers(item, pool):
    """All plausible matches. Exact name wins; then a beer's own 'aka'; then substring; then a close typo
    ('chelas', 'nadara', 'platy') against the whole name or any word of it."""
    t = norm(item)
    if not t or TO_GO_RE.search(item or ""):
        return []
    exact = [b for b in pool if norm(b.get("name","")) == t or norm(b.get("id","")) == t]
    if exact:
        return exact[:1]
    known_as = [b for b in pool if t in _aka(b)]
    if known_as:
        return known_as            # two beers sharing an aka is two matches: nobody guesses which
    if len(t) <= 3:
        return []
    sub = [b for b in pool if t in norm(b.get("name","")) or norm(b.get("name","")) in t]
    if sub:
        return sub
    sub = [b for b in pool if any(len(a) >= 4 and a in t for a in _aka(b))]      # "the coffee porter keg"
    if sub:
        return sub
    def close(a, b):
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8
    fuzzy = []
    for b in pool:
        words = [norm(w) for w in re.split(r"[\s\-/]+", b.get("name","")) if len(norm(w)) >= 4]
        if close(t, norm(b.get("name",""))) or any(close(t, w) for w in words):
            fuzzy.append(b)
    return fuzzy

SPLIT_RE = re.compile(r"\s*(?:,|&|\+|\band\b)\s*", re.I)

TALK_WORDS = frozenset((
    "i i'm im i've ive we we're you they he she it it's its that this these those there here my our your me us them "
    "got get gets getting have has had was were am is are be been did do does done can cant can't cannot could would should "
    "will wont won't didnt didn't dont don't not never nevermind mind just so then when if but or because finally think "
    "thought guess figure figured turn turned press pressed push pushed plug plugged fix fixed some any all everything "
    "something anything nothing ok okay yes no yep nope thanks thank please sorry hey hi lol "
    # what goes off and comes back on in a taproom that is not a beer
    "power screen tv tvs lights music heat heater wifi internet register registers printer ipad ipads pos ac fridge "
    "freezer dishwasher glycol chiller compressor phone phones speakers stereo").split())


def reads_like_talk(item):
    """'Nevermind I pressed some buttons', 'got it', 'the heat': what people say to each other, not the name of a beer.
    Only asked about a name that matched nothing on the wall, the recently-off list or the Also Pouring panel."""
    words = re.findall(r"[a-z']+", (item or "").lower())
    return not words or len(words) > 5 or any(w in TALK_WORDS for w in words)


def split_items(item):
    """'witbier and nadare' -> ['witbier', 'nadare']; single names pass through."""
    parts = [p.strip(" .,-") for p in SPLIT_RE.split(item) if p.strip(" .,-")]
    return parts if len(parts) > 1 else [item]


def match_beer(item, pool):
    m = match_beers(item, pool)
    return m[0] if len(m) == 1 else None


MEDAL_RANK = {"gold": 3, "silver": 2, "bronze": 1}
MEDAL_EMOJI = {"gold": ":first_place_medal:", "silver": ":second_place_medal:", "bronze": ":third_place_medal:"}

def beer_medals(b):
    """The beer's medal list, migrating the pre-Sept-2026 shape (medal/medalText) in place."""
    if not isinstance(b.get("medals"), list):
        b["medals"] = []
        if b.get("medal"):
            comp = re.sub(r"\s*(gold|silver|bronze)\s*", " ", b.get("medalText") or "", flags=re.I).strip().title().replace("Us Open", "US Open")
            b["medals"].append({"comp": comp, "level": str(b["medal"]).lower(), "year": b.get("medalYear"), "show": "wall"})
        b.pop("medal", None); b.pop("medalText", None); b.pop("medalYear", None)
    return b["medals"]

def medal_tag(b):
    """':first_place_medal:' for the plaque the tank shows right now, else ''."""
    year = datetime.now().year
    ms = [m for m in (b.get("medals") or []) if m.get("show", "wall") == "wall" and (not m.get("year") or year - m["year"] <= 2)]
    if not ms:
        return ""
    top = sorted(ms, key=lambda m: (MEDAL_RANK.get(m.get("level"), 0), m.get("year") or 0), reverse=True)[0]
    return " " + MEDAL_EMOJI.get(top.get("level"), ":medal:")


COLBY = "U08T34X7G"
_nudged = {}

def nudge_colby(item, text, channel):
    """Anything Computa punts goes to Colby as a DM with the original message - the queue file is only a log now."""
    key = norm(item)[:40]
    if time.time() - _nudged.get(key, 0) < 3600 or DRY:
        return
    _nudged[key] = time.time()
    try:
        slack("chat.postMessage", channel=COLBY,
              text=":grey_question: Couldn't handle *%s* in #%s:\n> %s" % (item, CHANNELS.get(channel, channel), (text or "").replace("\n", " / ")[:300]))
    except Exception as e:
        print("  ! nudge: %s" % e)


def whats_where(data):
    """One line each: what's pouring, what came off recently, what's on the side panel."""
    beers = data.get("beers", []); recent = data.get("recent", [])
    out = ["Pouring: " + (" \u00b7 ".join(b["name"] for b in beers) or "nothing")]
    if recent:
        out.append("Recently off: " + " \u00b7 ".join(b["name"] for b in recent[:8]))
    also = data.get("also") if isinstance(data.get("also"), list) else ALSO_DEFAULT
    out.append("Also pouring: " + " \u00b7 ".join(x["name"] for x in also if not x.get("na") and not x.get("out")))
    if any(x.get("out") for x in also):
        out.append("Off the panel: " + " \u00b7 ".join(x["name"] for x in also if x.get("out")))
    na = [x for x in also if x.get("na")]
    if na:                                    # not on the wall: the phone menu's N/A list
        out.append("N/A on the phone menu: " + " \u00b7 ".join("%s (%s)" % (x["name"], x.get("sub") or NO_FLAVOR) for x in na))
    return "\n".join(out)


def square_move(item, back):
    """An 86 (or a back) for something that isn't on the tap list: try the register.
    -> (ok, reply_or_None, label). Never raises."""
    if not (square and square.enabled()):
        return False, None, None
    try:
        return square.eighty_six(item, back=back, dry=DRY)
    except Exception as e:
        print("  ! square: %s" % e)
        return False, ":warning: Couldn't reach the register (%s) - Colby, check the Square token." % str(e)[:80], None


def square_aside(name, back):
    """A beer that kicked (or came back) also flips its register button - exact name only, never a guess."""
    if not (square and square.enabled()):
        return ""
    try:
        kind, res = square.resolve(name, floor=0.95)
        if kind != "one":
            return ""
        touched = square.set_sold_out(res, not back, dry=DRY)
        if any(how == "set" for _, how in touched):
            return "\n:convenience_store: Register button *%s* %s too." % (res["item_data"]["name"], "back on" if back else "marked kicked")
    except Exception as e:
        print("  ! square aside: %s" % e)
    return ""


def reaches():
    """Where a tap change lands, in words. The website is only named while its sync is switched on
    (Nov 2026: replies promised the website for weeks while the SpotHopper login was empty)."""
    try:
        if spothopper and spothopper.enabled():
            return "the board, the menu and the website"
    except Exception:
        pass
    return "the board and the menu"

def website_sync(data, queue):
    """Mirror beers.json onto plattparkbrewing.com after every commit. Failures are logged once, never fatal."""
    if not (spothopper and spothopper.enabled()) or DRY:
        return
    try:
        spothopper.login()
        ch = spothopper.sync(data.get("beers", []))
        print("  website: " + ("; ".join(ch) if ch else "already matched"))
        queue[:] = [q for q in queue if q.get("action") != "website_sync_failed"]
    except Exception as e:
        print("  ! website sync: %s" % e)
        if not any(q.get("action") == "website_sync_failed" for q in queue):
            queue.append({"action": "website_sync_failed", "item": str(e)[:160],
                          "logged": datetime.now().strftime("%Y-%m-%d %H:%M")})
            try:
                slack("chat.postMessage", channel=ALERT_CHANNEL,
                      text=":warning: The board and menu updated but the website's beer list didn't (%s). "
                           "Colby, the SpotHopper login may need a look. I'll retry on the next change." % str(e)[:100])
            except Exception:
                pass


# ---- the smart read: when the patterns above miss, ask Claude what the message meant ----
# Only when a key exists (repo secret ANTHROPIC_API_KEY), only for messages that name a beer we know or
# @mention Computa, and only through the same actions, validation and replies as the typed commands -
# Claude proposes, the code disposes. A fraction of a cent per message, about two seconds.
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.environ.get("COMPUTA_MODEL", "claude-haiku-5-5")
LLM_SYSTEM = (
    "You translate one Slack message from brewery staff into commands for Computa, the tap-board bot at "
    "Platt Park Brewing. You are given the message, the beers pouring, the beers recently taken off, and the "
    "Also Pouring side panel (ciders, kombucha, wine, cocktails). Reply with JSON only: "
    '{"commands":[...]} where each command is one of:\n'
    '{"action":"remove","item":NAME}  - 86 / kicked / out / gone / take it off\n'
    '{"action":"back","item":NAME,"bbl":NUMBER_OR_NULL,"size":10_OR_20_OR_NULL}  - back on / tapped / level update\n'
    '{"action":"lastkeg","item":NAME}  {"action":"nolastkeg","item":NAME}\n'
    '{"action":"price","item":NAME,"price":NUMBER}  {"action":"price10","item":NAME,"price":NUMBER}\n'
    '{"action":"abv","item":NAME,"abv":NUMBER}\n'
    '{"action":"wall","item":NAME,"text":SHORT_LINE}  {"action":"note","item":NAME,"text":LINE}\n'
    '{"action":"style","item":NAME,"style":STYLE}  - what kind of beer it is ("update X to Schwarzbier", "X is a pilsner '
    'not a lager"); a tagline or description is "wall", never "style", and a style is never "wall"\n'
    '{"action":"sash","item":NAME,"sash":"guest tap"|null}\n'
    '{"action":"adjunct","item":NAME,"what":"lactose, wheat"}\n'
    '{"action":"also_rm","item":NAME}  {"action":"also_add","item":NAME,"sub":TEXT,"price":"9"}\n'
    '{"action":"status"}\n'
    "na_pouring lists non-alcoholic pours (they are on the phone menu, not the wall). Change one only when the message "
    "says N/A or non-alcoholic, with also_add and its exact name; plain 'kombucha' always means Hard Kombucha. "
    "Use the exact beer name from the lists. Only commands the message clearly intends; several if it says several. "
    "Conversation, questions, plans for later, maintenance talk, or anything ambiguous -> {\"commands\":[]}. "
    "Food and register items are not beers - leave them out."
)

def llm_parse(text, data, woke):
    if not ANTHROPIC_KEY:
        return []
    beers  = [b["name"] for b in data.get("beers", [])]
    recent = [b["name"] for b in data.get("recent", [])]
    rows   = data.get("also") if isinstance(data.get("also"), list) else ALSO_DEFAULT
    also   = [x.get("name", "") for x in rows if not x.get("na")]
    na     = [x.get("name", "") for x in rows if x.get("na")]
    payload = {"model": LLM_MODEL, "max_tokens": 500, "system": LLM_SYSTEM,
               "messages": [{"role": "user", "content": json.dumps({
                   "message": text, "pouring": beers, "recently_off": recent, "also_pouring": also, "na_pouring": na,
                   "computa_mentioned": bool(woke)})}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(payload).encode(),
                                 headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            out = json.load(r)
        raw = "".join(c.get("text", "") for c in out.get("content", []) if c.get("type") == "text")
        raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
        cmds = json.loads(raw).get("commands", [])
    except Exception as e:
        print("  ! llm: %s" % e)
        return []
    out = []
    for c in cmds[:12]:
        if not isinstance(c, dict): continue
        a = c.get("action"); item = str(c.get("item") or "").strip()
        try:
            if a == "status": out.append(("status", "", None))
            elif a in ("remove", "lastkeg", "nolastkeg", "also_rm") and item: out.append((a, item, None))
            elif a == "back" and item:
                line = "%s is back on" % item
                if c.get("bbl"):
                    line += ", %sbbl" % c["bbl"] + (" in a %sbbl" % int(c["size"]) if c.get("size") else "")
                out.append(("back", item, line))
            elif a in ("price", "price10") and item: out.append((a, item, float(c["price"])))
            elif a == "abv" and item: out.append(("abv", item, float(c["abv"])))
            elif a in ("wall", "note") and item and c.get("text"): out.append((a, item, str(c["text"]).strip()))
            elif a == "style" and item and c.get("style"): out.append(("style", item, str(c["style"]).strip()))
            elif a == "sash" and item: out.append(("sash", item, c.get("sash") or None))
            elif a == "adjunct" and item: out.append(("adjunct", item, str(c.get("what") or "none")))
            elif a == "also_add" and item: out.append(("also_add", item, {"sub": str(c.get("sub") or ""), "price": (str(c["price"]) if c.get("price") else None)}))
        except Exception:
            continue
    return out

def about_a_beer(text, data):
    """Cheap gate before spending an API call: does the message name something we know?"""
    t = norm(text)
    names = [b.get("name", "") for b in data.get("beers", [])] + [b.get("name", "") for b in data.get("recent", [])]
    names += [x.get("name", "") for x in (data.get("also") if isinstance(data.get("also"), list) else ALSO_DEFAULT)]
    toks = [x for x in re.findall(r"[a-z0-9]+", text.lower()) if len(x) >= 3]
    for n in names:
        if not n: continue
        if norm(n) and norm(n) in t: return True
        for w in re.split(r"[\s\-/]+", n):
            w = norm(w)
            if len(w) < 3: continue
            for x in toks:
                # "wit" -> Witbier, "plattmo" -> Plattmosphere, "nadara" -> Nadare
                if x == w or x in ("wit", "tsd") or (len(x) >= 5 and (w.startswith(x) or difflib.SequenceMatcher(None, w, x).ratio() >= 0.8)):
                    return True
    return False

def describe(cmds):
    """'86 Witbier · Plattmosphere back on 9bbl' - what Claude read, so people learn the phrasing."""
    bits = []
    for a, item, extra in cmds:
        if a == "remove": bits.append("86 " + item)
        elif a == "back": bits.append(extra if isinstance(extra, str) else item + " is back on")
        elif a in ("price", "price10"): bits.append("%s %s$%.2f" % (item, "10oz " if a == "price10" else "", extra))
        elif a == "abv": bits.append("%s %s%%" % (item, extra))
        elif a == "lastkeg": bits.append(item + " on last keg")
        elif a == "nolastkeg": bits.append(item + " not on last keg")
        elif a == "status": bits.append("status")
        elif a == "style": bits.append("%s style: %s" % (item, extra))
        else: bits.append("%s %s" % (a.replace("_", " "), item))
    return " \u00b7 ".join(bits)


DIDNT_CATCH = (":thinking_face: Didn't catch that. One command per line, like:\n"
               "`86 nadare` · `nadare is back on, 4bbl in a 10bbl` · `nadare is on last keg` · "
               "`nadare is now $8 and $6 for 10oz` · `nadare wall line: Rice Lager · crisp` · `nadare style: Rice Lager` · "
               "`New beer: Name — Style, 5.2%, notes`")

def unslack(text):
    """Slack sends & < > as &amp; &lt; &gt;. Dec 10 2026: 'crisp & hoppy' went into beers.json as 'crisp &amp; hoppy'
    and the QR menu printed the entity. Everything Computa stores comes through here first."""
    return (text or "").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def handle(msg, data, queue, channel):
    msg = dict(msg, text=unslack(msg.get("text", "")))
    text = msg["text"]
    cmds = parse_all(text)
    read_as = ""
    if not cmds and ANTHROPIC_KEY and "`" not in text and len(text) <= 600 and (mentioned(text) or about_a_beer(text, data)):
        cmds = llm_parse(SENT_USING_RE.sub("", text), data, mentioned(text))
        if cmds:
            read_as = ":sparkles: Read that as: " + describe(cmds) + "\n"
            print("  [llm] " + describe(cmds))
    if not cmds:
        # @mentioned and nothing understood: say so instead of failing silently (Sept 30 ask)
        if mentioned(text):
            return None, (channel, msg["ts"], DIDNT_CATCH)
        return None
    changes, replies = [], []
    for action, item, extra in cmds:
        # "86 witbier and nadare": run the same action once per name
        parts = split_items(item) if (action in ("remove", "back", "lastkeg") and isinstance(item, str)) else [item]
        for part in parts:
            r = handle_one(msg, data, queue, channel, action, part, extra)
            if r:
                if r[0]: changes.append(r[0])
                if r[1]: replies.append(r[1][2])
    if read_as and replies:
        replies[0] = read_as + replies[0]
    if len(cmds) == 1 and len(changes) <= 1:
        # single command: identical shape to before
        return (changes[0] if changes else None), ((channel, msg["ts"], "\n".join(replies)) if replies else None)
    return ("; ".join(changes) or None), ((channel, msg["ts"], "\n".join(replies)) if replies else None)


def handle_one(msg, data, queue, channel, action, item, extra):
    ts = msg["ts"]
    beers  = data.setdefault("beers", [])
    recent = data.setdefault("recent", [])
    reply = change = None

    if action == "cellar":
        try:
            cellar_sync(force=True, reply=(channel, ts))
        except Exception as e:
            print("cellar: %s" % e)
        return None

    if action == "remove":
        hits = match_beers(item, beers)
        if len(hits) > 1:
            reply = (":grey_question: *%s* could be %s - which one?" %
                     (item, " or ".join("*"+h["name"]+"*" for h in hits)))
            b = None
        else:
            b = hits[0] if hits else None
        gone = None if b or reply else match_beer(item, recent)
        if gone:
            reply = ":information_source: *%s* is already off the board%s. Say _\"%s is back on\"_ to bring it back." % (
                gone["name"], (" (since %s)" % gone["offSince"]) if gone.get("offSince") else "", gone["name"])
        if b:
            beers.remove(b)
            b["offSince"] = datetime.now().strftime("%Y-%m-%d")
            recent.insert(0, b); data["recent"] = recent[:12]
            change = "86 " + b["name"]
            reply = (":white_check_mark: 86'd *%s* - off %s within a "
                     "couple of minutes.\nSay _\"%s is back on\"_ when it returns." % (b["name"], reaches(), b["name"]))
            reply += square_aside(b["name"], back=False)
        elif not reply and norm(re.sub(r"^(?:the|that|this)\s+", "", item.strip(), flags=re.I)) in ("askyourbartender", "askthebartender", "askbartender"):
            # "86 ask your bartender" (Dec 22 2026): the row that says it is what they want gone
            bare = [x for x in also_list(data) if not x.get("na") and not x.get("out") and not _flavors(x)]
            if len(bare) == 1:
                bare[0]["out"] = True
                change = "also pouring: %s out" % bare[0]["name"]
                reply = ":white_check_mark: *%s* is off the board. Say _\"%s is back\"_ when it returns." % (bare[0]["name"], bare[0]["name"].lower())
            elif bare:
                reply = ":grey_question: Which one? %s. Say _\"86 %s\"_." % (" \u00b7 ".join(x["name"] for x in bare), bare[0]["name"].lower())
            else:
                reply = ":grey_question: Nothing on the panel says _ask your bartender_ right now."
        elif not reply and match_also(item, data.get("also") if isinstance(data.get("also"), list) else ALSO_DEFAULT):
            meant = rows_meant(item, also_list(data))
            on = [x for x in meant if not x.get("out")]          # "86 cider" with one cider already off means the other
            side = on[0] if on else meant[0]
            if len(on) > 1:
                reply = ":grey_question: Which one - %s? Say _\"86 %s\"_." % (" or ".join("*%s*" % x["name"] for x in on), on[0]["name"].lower())
            elif side.get("out"):
                reply = ":information_source: *%s* is already off the board. Say _\"%s is back\"_ when it returns." % (side["name"], side["name"].lower())
            else:
                if _flavors(side):
                    side["held"] = side["sub"]                   # "<row> is back" puts this line back
                set_flavors(side, [])
                change = "also pouring: %s out" % side["name"]
                if side.get("na"):
                    same = (" Say _\"%s is back\"_ if it's the same again." % side["name"].lower()) if side.get("held") else ""
                    reply = (":white_check_mark: *%s* is out - the phone menu's N/A line goes back to plain. Say _\"%s is now <maker and flavor>\"_ "
                             "when the next one's on.%s" % (side["name"], side["name"].lower(), same))
                else:
                    side["out"] = True                           # off the wall and the phone menu until it is back
                    reply = (":white_check_mark: *%s* is off the board. Say _\"%s is back\"_ when it returns, or _\"%s is now <flavor>\"_ "
                             "for a new one." % (side["name"], side["name"].lower(), side["name"].lower()))
        elif not reply and match_flavor(item, also_list(data))[0]:
            row, fl = match_flavor(item, also_list(data))
            take_off(row, fl)
            change = "also pouring: %s -%s" % (row["name"], fl)
            if not _flavors(row) and not row.get("na"):
                row["out"] = True                                # that was the last one under it: the row goes too
                reply = (":white_check_mark: *%s* is off, and with nothing left under it *%s* is off the board too. Say _\"%s is back\"_ "
                         "when it returns." % (fl, row["name"], fl.lower()))
            else:
                reply = (":white_check_mark: *%s* is off - %s now reads _%s_. Say _\"%s is back\"_ when it returns." % (fl, row["name"], row["sub"], fl.lower()))
        elif not reply:
            ok, sq_reply, _ = square_move(item, back=False)
            if sq_reply:
                reply = sq_reply
                if ok: change = None          # nothing in beers.json changed; Square holds the state
            else:
                queue.append({"ts": ts, "action": "remove_unmatched", "item": item, "text": msg.get("text", "")})
                nudge_colby(item, msg.get("text", ""), channel)
                reply = ":grey_question: Didn't find *%s*.\n%s" % (item, whats_where(data))

    elif action == "back":
        b = match_beer(item, recent)
        already = match_beer(item, beers)
        side_rows = data.get("also") if isinstance(data.get("also"), list) else []
        if b:
            recent.remove(b); b.pop("offSince", None)
            b["tappedDaysAgo"] = 0
            lvl = read_level(extra if isinstance(extra, str) else msg.get("text", ""), b)
            fresh_keg(b, lvl)
            px = refresh_ten_oz(b, beers)
            beers.append(b)
            change = b["name"] + " back on" + ("; %s 10oz $%.2f" % (b["name"], b["price10"]) if px else "")
            reply = ":beer: *%s* is back on - it'll reappear shortly.%s" % (b["name"], lvl)
            reply += square_aside(b["name"], back=True) + px
        elif already:
            lvl = read_level(extra if isinstance(extra, str) else msg.get("text", ""), already)
            if lvl:
                change = already["name"] + " level"
                reply = ":beer: *%s* is pouring -%s" % (already["name"], lvl)
            else:
                reply = ":beer: *%s* is already pouring - nothing to do. Add a level to update it: _\"%s is back on, 6bbl in a 10bbl\"_." % (already["name"], already["name"])
        elif len(off_rows(item, side_rows)) > 1:             # "cider is back" with both ciders off
            off = off_rows(item, side_rows)
            reply = ":grey_question: Which one is back - %s? Say _\"%s is back\"_." % (" or ".join("*%s*" % x["name"] for x in off), off[0]["name"].lower())
        elif off_rows(item, side_rows):
            side = off_rows(item, side_rows)[0]              # "seasonal cider is back": off the board, and it remembers its line
            how = bring_back(side)
            change = "also pouring: %s back" % side["name"]
            if how == "last" and side.get("off"):            # it emptied one drink at a time: only the last of them is assumed back
                reply = (":information_source: *%s* is back on the board reading _%s_. Still 86'd from it: %s - say _\"%s is back\"_ for each one that is."
                         % (side["name"], side["sub"], " \u00b7 ".join(side["off"]), side["off"][0].lower()))
            elif how == "bare":
                reply = (":white_check_mark: *%s* is back on the board - say _\"%s is now <flavor>\"_ to put what's pouring under it."
                         % (side["name"], side["name"].lower()))
            else:
                reply = ":white_check_mark: *%s* is back - %s reads _%s_ again." % (side["name"], where_it_shows(side), side["sub"])
            reply += square_aside(side["name"], back=True)
        elif held_row(item, side_rows):
            side = held_row(item, side_rows)                 # an N/A line that was emptied: it was never off the wall, it only lost its line
            side["sub"] = side.pop("held")
            side.pop("out", None)
            change = "also pouring: %s back" % side["name"]
            reply = ":white_check_mark: *%s* is back - %s reads _%s_ again." % (side["name"], where_it_shows(side), side["sub"])
            reply += square_aside(side["name"], back=True)
        elif not match_also(item, side_rows) and match_off(item, side_rows)[0]:
            row, fl = match_off(item, side_rows)             # "fireside cider is back": one drink that was 86'd from its row
            put_back(row, fl)                                # (a word that means a whole row - "cider" - never lands here)
            row.pop("out", None)
            change = "also pouring: %s +%s" % (row["name"], fl)
            reply = ":white_check_mark: *%s* is back - %s now reads _%s_." % (fl, row["name"], row["sub"])
            reply += square_aside(fl, back=True)
        elif says_na(item) and match_also(item, also_list(data)):
            side = match_also(item, also_list(data))         # "na kombucha is back": a line, not a beer with a record to restore
            reply = ":grey_question: Tell me what's on and the phone menu follows: _\"%s is now <maker and flavor>\"_." % side["name"].lower()
        else:
            if reads_like_talk(item) and not mentioned(msg.get("text", "")):
                # Dec 18 2026, after a power cut: "Nevermind I pressed some buttons and got it back on" was read as two
                # beers coming back. The bartender got twenty lines about the recently-off list and Colby two DMs.
                return None
            ok, sq_reply, _ = square_move(item, back=True)
            if sq_reply:
                reply = sq_reply
            else:
                queue.append({"ts": ts, "action": "restore_unknown", "item": item, "text": msg.get("text", "")})
                nudge_colby(item, msg.get("text", ""), channel)
                reply = (":grey_question: *%s* isn't on the recently-off list, so I don't have its price and tank. "
                         "For a brand-new beer: _\"New beer: Name \u2014 Style, 5.2%%, notes\"_.\n%s" % (item, whats_where(data)))

    elif action == "pick":
        b = match_beer(item, beers)
        if b:
            for x in beers: x.pop("pick", None)
            b["pick"] = True
            change = "brewers' pick " + b["name"]
            reply = ":star: *%s* is the brewers' pick - it's on the board, top and centre." % b["name"]
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "nopick":
        had = [x["name"] for x in beers if x.pop("pick", None)]
        change = "brewers' pick cleared" if had else None
        reply = ":white_check_mark: Brewers' pick cleared." if had else ":information_source: There wasn't a brewers' pick set."

    elif action == "lastkeg":
        b = match_beer(item, beers)
        if b:
            b["vessel"], cap = VESSELS["1/2 BBL"]
            b["vesselLabel"] = "1/2 BBL"
            b["remainingOz"] = min(b.get("remainingOz", cap), int(cap * 0.55))
            b["sash"] = "last keg"
            # someone at the bar just told us what this beer is pouring from: that is a measurement, and an older
            # sheet reading must not redraw it as a tank (Nov 18 2026: it did, to Nadare)
            b["levelAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            change = b["name"] + " last keg"
            reply = ":hourglass: *%s* marked last keg - the sash is up on the board." % b["name"]
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "nolastkeg":
        b = match_beer(item, beers)
        if b:
            had = b.pop("sash", None) == "last keg"
            change = (b["name"] + " sash off") if had else None
            reply = (":white_check_mark: LAST KEG sash is off *%s*." % b["name"]) if had else \
                    (":information_source: *%s* wasn't marked last keg." % b["name"])
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "medal":
        comp_said, level, year = extra
        comp, earns_wall = MEDAL_COMPS[comp_said]
        b = match_beer(item, beers) or match_beer(item, recent)
        if b:
            ms = beer_medals(b)
            # the same medal said twice (or said first without the year) updates, never duplicates
            hit = next((x for x in ms if x["comp"] == comp and x["level"] == level
                        and (x.get("year") == year or not year or not x.get("year"))), None)
            if hit:
                if year: hit["year"] = year
                hit["show"] = "wall" if earns_wall else "site"
            else:
                ms.append({"comp": comp, "level": level, "year": year, "show": "wall" if earns_wall else "site"})
            if earns_wall:
                # one plaque per tank: an older wall medal on the same beer steps down to the menu
                for x in ms:
                    if x is not hit and x.get("show") == "wall" and x["comp"] == comp and x["level"] == level and (x.get("year") or 0) < (year or 0):
                        x["show"] = "menu"
                yr = (" %d" % year) if year else ""
                change = "%s %s %s%s" % (b["name"], comp, level, yr)
                reply = (":medal: *%s* · %s %s%s - plaque on the tank, line on the menu, both within a couple of minutes."
                         "%s" % (b["name"], comp, level, yr,
                                 "" if year else "\nNo year given, so it never ages off the wall - say _\"%s medal: %s %s YYYY\"_ to date it." % (b["name"], comp, level)))
            else:
                change = "%s %s %s (record)" % (b["name"], comp, level)
                reply = (":ledger: Logged *%s* · %s %s%s for the record. Points-based medals stay off the wall and the "
                         "menu - it's in beers.json for the website and the sell sheet." % (b["name"], comp, level, (" %d" % year) if year else ""))
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list or the recently-off list." % item

    elif action in ("offwall", "onwall"):
        b = match_beer(item, beers) or match_beer(item, recent)
        if b:
            want = "wall" if action == "onwall" else "menu"
            ms = beer_medals(b)
            hits = [x for x in ms if (extra in ("medal", "medals", "plaque") or x["level"] == extra)
                    and x.get("show") != "site" and x.get("show", "wall") != want]
            if action == "onwall" and any(not MEDAL_COMPS.get(x["comp"].lower(), ("", True))[1] for x in hits):
                hits = [x for x in hits if MEDAL_COMPS.get(x["comp"].lower(), ("", True))[1]]
            for x in hits:
                x["show"] = want
            if hits:
                what = ", ".join("%s %s%s" % (x["comp"], x["level"], (" %d" % x["year"]) if x.get("year") else "") for x in hits)
                change = "%s %s %s" % (b["name"], what, "on wall" if want == "wall" else "off wall")
                reply = ((":white_check_mark: *%s* · %s is back on the wall." if want == "wall" else
                          ":white_check_mark: *%s* · %s is off the wall - it stays on the menu line.") % (b["name"], what))
            else:
                reply = ":information_source: *%s* has no %s to move." % (b["name"], "wall medal" if want == "menu" else "medal for the wall")
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action in ("wall", "note"):
        b = match_beer(item, beers)
        if b:
            # Dec 10 2026: "Belle Luci wall line: crisp & hoppy" was answered with a tick and the TV kept its old
            # line. The TV draws the style with the note under it and only falls back to "wall" for a beer with
            # no note; the QR menu is what prints "wall". So a wall line now lands in both places, and the reply
            # says what each one reads.
            style = (b.get("style") or "").strip()
            if action == "note":
                b["note"] = extra
            else:
                tag = set_wall_line(b, extra)
                if b.get("note") and tag:
                    b["note"] = tag
            change = "%s %s line" % (b["name"], action)
            on_tv = ("%s / %s" % (style, b["note"]) if style else b["note"]) if b.get("note") else (b.get("wall") or style)
            reply = ":pencil2: *%s* now reads _%s_ on the wall" % (b["name"], on_tv)
            reply += (" and _%s_ on the menu." % b["wall"]) if action == "wall" else "."
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action in ("late", "closed", "normalhours"):
        hours = data.setdefault("hours", {})
        late = hours.setdefault("late", []); closed = hours.setdefault("closed", [])
        for lst in (late, closed):
            while item in lst: lst.remove(item)
        if action == "late":
            late.append(item); change = "late night " + item
            reply = ":night_with_stars: Board stays up till midnight on %s." % item
        elif action == "closed":
            closed.append(item); change = "closed " + item
            reply = ":no_entry: Board shows *Closed today* on %s." % item
        else:
            change = "normal hours " + item
            reply = ":white_check_mark: Normal hours on %s." % item
        hours["late"] = sorted(set(late)); hours["closed"] = sorted(set(closed))

    elif action == "report":
        queue.append({"ts": ts, "action": "report", "item": item, "text": msg.get("text", ""),
                      "logged": datetime.now().strftime("%Y-%m-%d %H:%M")})
        nudge_colby(item, msg.get("text", ""), channel)
        reply = ":eyes: Got it - flagged for Colby. If you want me to change it, tell me what it should say."

    elif action == "status":
        lines = ["%s%s" % (b["name"], (" (last keg)" if b.get("sash") == "last keg" else "") + (" :star:" if b.get("pick") else "") + medal_tag(b))
                 for b in beers]
        reply = ":beers: *%d on the wall:* %s\nLast change: %s" % (len(beers), " \u00b7 ".join(lines), data.get("updatedBy", "?"))
        gone = [x["name"] for x in (data.get("also") if isinstance(data.get("also"), list) else []) if x.get("out")]
        if gone:                                             # the tick an 86 gets does not say how a row returns: say it here
            reply += "\n:zzz: *Off the Also Pouring panel:* %s - say _\"%s is back\"_ when it returns." % (" \u00b7 ".join(gone), gone[0].lower())
        if square and square.enabled():
            try:
                so = square.status()
                reply += "\n:no_entry_sign: *Sold out at the register:* " + (" \u00b7 ".join(n for n, _ in so) if so else "nothing")
            except Exception as e:
                reply += "\n:warning: Couldn't read the register (%s)." % str(e)[:60]

    elif action == "style":
        b = match_beer(item, beers)
        if b and could_be_style(extra):
            set_style(b, extra)
            change = "%s -> %s" % (b["name"], extra)
            reply = ":arrows_counterclockwise: *%s* updated to _%s_." % (b["name"], b["style"])
        elif b:
            reply = ":grey_question: Left *%s* as it is - _%s_ doesn't read like a beer style." % (b["name"], extra)
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "flavor":
        b = match_beer(item, beers)
        if b and not looks_like_style(extra):
            # "Plattmosphere is now caught up" names a beer and is not a style. Said on its own (or to Computa) it gets
            # the line that does set one; as one line of a longer post it was people talking, and gets nothing.
            said = SENT_USING_RE.sub("", msg.get("text", ""))
            if len([l for l in said.split("\n") if l.strip()]) > 1 and not mentioned(said):
                return None
            reply = ":grey_question: Left *%s* as it is - _%s_ doesn't read like a beer style. " % (b["name"], extra)
            reply += (("If it is one, type _%s style: %s_." % (b["name"].lower(), extra)) if could_be_style(extra) else
                      ("To change its style, type _%s style:_ and the style." % b["name"].lower()))
        elif b:
            set_style(b, extra)
            change = "%s -> %s" % (b["name"], extra)
            reply = ":arrows_counterclockwise: *%s* updated to _%s_." % (b["name"], b["style"])
        else:
            side = match_also(item, also_list(data))
            if side:
                side["sub"] = extra; forget_off(side); change = "also pouring: ~%s" % side["name"]
                reply = ":pencil2: *%s* now reads _%s_ on %s." % (side["name"], extra, where_it_shows(side))
                if side.get("na"):
                    reply += " It isn't on the wall, and Hard Kombucha is untouched."
            elif says_na(item):
                queue.append({"ts": ts, "action": "flavor_offlist", "item": item, "flavor": extra, "text": msg.get("text", "")})
                reply = ":grey_question: There's no N/A line for *%s* yet - logged for Colby." % na_core(item)
            else:
                queue.append({"ts": ts, "action": "flavor_offlist", "item": item, "flavor": extra,
                              "text": msg.get("text", "")})
                reply = ":grey_question: *%s* isn't on the tap list or the Also Pouring panel - logged for Colby." % item

    elif action == "na_ask":
        side = match_also(item, also_list(data))
        if side:
            now = (side.get("sub") or "").strip()
            reply = (":grey_question: New N/A kombucha? The phone menu's N/A line reads _%s_ right now. To change it, type _na kombucha is now_ "
                     "followed by the maker and flavor. (Plain _kombucha_ still means the hard one on the wall.)" % (now or NO_FLAVOR))
        else:
            queue.append({"ts": ts, "action": "flavor_offlist", "item": item, "flavor": "", "text": msg.get("text", "")})
            reply = ":grey_question: There's no N/A kombucha line set up yet - logged for Colby."

    elif action == "sash":
        b = match_beer(item, beers)
        if b:
            if extra:
                b["sash"] = extra; b["guest"] = (extra.lower() == "guest tap") or b.get("guest", False)
                change = "%s sash: %s" % (b["name"], extra)
                reply = ":label: *%s* now wears a *%s* sash on the wall." % (b["name"], extra.upper())
            else:
                b.pop("sash", None); b.pop("guest", None); change = b["name"] + " sash off"
                reply = ":white_check_mark: Sash off *%s*." % b["name"]
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "also_rm":
        lst = also_list(data); it = match_also(item, lst)
        if it:
            lst.remove(it); change = "also pouring: -%s" % it["name"]
            reply = ":white_check_mark: *%s* is off the Also Pouring panel - the wall updates in a couple of minutes." % it["name"]
        else:
            reply = ":grey_question: *%s* isn't on the Also Pouring panel. It has: %s" % (item, " \u00b7 ".join(x["name"] for x in lst))

    elif action == "also_add":
        lst = also_list(data); it = match_also(item, lst)
        sub = (extra or {}).get("sub") or ""; price = (extra or {}).get("price")
        if it:
            returned = False
            if sub:
                it["sub"] = sub; forget_off(it)
            elif it.get("out"):                              # Dec 22 2026: "seasonal cider to also pouring $9" for a row that is
                bring_back(it); returned = True              # off the board got a tick and stayed off. It means: put it on.
            if price: it["price"] = "$" + price.replace(" ", "")
            change = ("also pouring: %s back" if returned else "also pouring: ~%s") % it["name"]
            reply = ((":white_check_mark: *%s* is back on Also Pouring: _%s_ %s" if returned else ":pencil2: *%s* updated on Also Pouring: _%s_ %s")
                     % (it["name"], it.get("sub", ""), it.get("price", "")))
        else:
            new = {"name": item.strip(), "sub": sub, "price": ("$" + price.replace(" ", "")) if price else ""}
            lst.append(new); change = "also pouring: +%s" % new["name"]
            reply = ":white_check_mark: *%s* added to Also Pouring%s." % (new["name"], "" if new["price"] else " - add a price with _\"%s to also pouring $9\"_" % new["name"])

    elif action == "also_flavor_add":
        lst = also_list(data); row = match_also(item, lst)
        if row:
            fl = extra.strip()
            was_off = next((x for x in row.get("off") or [] if norm(x) == norm(fl)), None)
            if was_off:                                      # a drink 86'd from this row: back in its own place
                put_back(row, was_off)
            else:
                have = _flavors(row)
                if norm(fl) not in [norm(f) for f in have]:
                    have.append(style_case(fl))
                set_flavors(row, have)
            row.pop("held", None); row.pop("out", None)      # something is under it again: the row is on
            change = "also pouring: %s +%s" % (row["name"], fl)
            reply = ":pencil2: %s now reads _%s_." % (row["name"], row["sub"])
        else:
            reply = ":grey_question: *%s* isn't a category on the Also Pouring panel. It has: %s" % (item, " \u00b7 ".join(x["name"] for x in lst))

    elif action == "also_rm_row":
        lst = also_list(data); row = match_also(item, lst)
        if row:
            lst.remove(row); change = "also pouring: -%s" % row["name"]
            reply = ":white_check_mark: *%s* row is off the Also Pouring panel." % row["name"]
        else:
            reply = ":grey_question: *%s* isn't on the Also Pouring panel. It has: %s" % (item, " \u00b7 ".join(x["name"] for x in lst))

    elif action == "also_flavor_swap" or (action == "also_replace" and not match_also(item, also_list(data)) and match_flavor(item, also_list(data))[0]):
        lst = also_list(data); new = extra if isinstance(extra, str) else extra.get("new", "")
        row, fl = match_flavor(item, lst)
        if row:
            set_flavors(row, [style_case(new) if f == fl else f for f in _flavors(row)])
            change = "also pouring: %s %s -> %s" % (row["name"], fl, new)
            reply = ":arrows_counterclockwise: %s now reads _%s_." % (row["name"], row["sub"])
        else:
            reply = ":grey_question: Couldn't find *%s* on the Also Pouring panel. It has: %s" % (item, " \u00b7 ".join("%s (%s)" % (x["name"], x.get("sub", "")) for x in lst))

    elif action == "also_replace":
        lst = also_list(data); row = match_also(item, lst)
        if row:
            old = row["name"]
            row["name"] = " ".join(w if w[:1].isupper() else w.capitalize() for w in extra["new"].split())
            row["sub"] = extra.get("sub") or NO_FLAVOR; forget_off(row)
            if extra.get("price"): row["price"] = "$" + extra["price"].replace(" ", "")
            change = "also pouring: %s -> %s" % (old, row["name"])
            reply = ":arrows_counterclockwise: *%s* replaced by *%s* in the same spot: _%s_ %s" % (old, row["name"], row["sub"], row.get("price", ""))
        else:
            reply = ":grey_question: *%s* isn't on the Also Pouring panel. It has: %s" % (item, " \u00b7 ".join(x["name"] for x in lst))

    elif action == "adjunct":
        b = match_beer(item, beers)
        if b:
            adj = [a.strip() for a in re.split(r"\s*(?:,|and|&|·)\s*", extra) if a.strip() and a.strip().lower() not in ("none", "nothing")]
            if adj:
                b["adjuncts"] = adj
                change = "%s contains %s" % (b["name"], ", ".join(adj))
                reply = ":warning: *%s* now shows _contains %s_ under its name on the wall and the menu." % (b["name"], ", ".join(adj))
            else:
                b.pop("adjuncts", None); change = b["name"] + " adjuncts cleared"
                reply = ":white_check_mark: *%s* allergen line cleared." % b["name"]
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "price" and (extra > 20 or re.search(r"1/6|1/2|1/4|sixtel|half\s*bbl|half\s*barrel|\bkegs?\b|crowler|growler|pitcher|4\s*-?\s*p(?:ac)?k|case|wholesale", item + " " + msg.get("text", ""), re.I)):
        # Oct 25 2026: "New Plattmosphere price for 1/6 is $90" set the wall's PINT price to $90
        _b = match_beer(item, beers); _n = _b["name"] if _b else "<beer>"
        reply = (":raised_hand: That reads like a keg / to-go / wholesale price, not a pint, so I didn't change the wall. "
                 "For a pint: _\"%s is now $X\"_ \u00b7 10oz: _\"%s 10oz is now $X\"_" % (_n, _n))

    elif action == "price10" and (extra > 15 or re.search(r"1/6|1/2|sixtel|\bkegs?\b|crowler|growler|pitcher", item, re.I)):
        reply = ":raised_hand: $%.2f is more than a 10oz pour costs - I didn't change it. Say _\"<beer> 10oz is now $X\"_." % extra

    elif action == "prices":
        # read_prices(): a pint price, a 10oz price, or both, said any of the ways people say them
        pint, ten = extra
        b = match_beer(item, beers)
        if not b and not mentioned(msg.get("text", "")):
            return None                       # "pitchers are $13 and $15": money, but not a beer on the wall - people talking
        nm = b["name"] if b else "<beer>"
        if ((pint or 0) > 20 or (ten or 0) > 15
                or re.search(r"1/6|1/2|1/4|sixtel|half\s*bbl|half\s*barrel|\bkegs?\b|crowler|growler|pitcher|4\s*-?\s*p(?:ac)?k|case|wholesale",
                             item + " " + msg.get("text", ""), re.I)):
            reply = (":raised_hand: That reads like a keg / to-go / wholesale price, not a pint, so I didn't change the wall. "
                     "For a pint: _\"%s is now $X\"_ \u00b7 10oz: _\"%s 10oz is now $X\"_" % (nm, nm))
        elif not b:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item
        elif pint is not None and ten is not None and ten >= pint:
            reply = (":raised_hand: A 10oz at $%.2f beside a pint at $%.2f doesn't add up, so I left *%s* alone. "
                     "Say it like _\"%s is now $X and $Y for 10oz\"_." % (ten, pint, b["name"], b["name"]))
        elif pint is not None and ten is not None:
            was = "$%.2f and %s" % (float(b.get("price") or 0), ("$%.2f" % float(b["price10"])) if b.get("price10") else "no 10oz price")
            b["price"], b["price10"] = pint, ten
            change = "%s $%.2f; %s 10oz $%.2f" % (b["name"], pint, b["name"], ten)
            reply = ":moneybag: *%s* is now $%.2f a pint and $%.2f for 10oz (was %s)." % (b["name"], pint, ten, was)
        elif pint is not None:
            old = b.get("price"); b["price"] = pint
            change = "%s $%.2f" % (b["name"], pint)
            reply = ":moneybag: *%s* pint is now $%.2f (was $%.2f). Change the 10oz too if it moved: _\"%s 10oz is now $X\"_" % (b["name"], pint, old or 0, b["name"])
        else:
            b["price10"] = ten
            change = "%s 10oz $%.2f" % (b["name"], ten)
            reply = ":moneybag: *%s* 10oz is now $%.2f." % (b["name"], ten)

    elif action == "price_ask":
        b = match_beer(item, beers)
        if not b and not match_also(item, also_list(data)) and not mentioned(msg.get("text", "")):
            return None                       # "happy hour is now $1 off pints": not a beer, not a row, not said to Computa
        if b:
            reply = (":grey_question: That reads like a price for *%s*, but I couldn't tell which number is which, so nothing changed. "
                     "Say it like _\"%s is now $X and $Y for 10oz\"_." % (b["name"], b["name"]))
        elif match_also(item, also_list(data)):
            side = match_also(item, also_list(data))
            reply = (":grey_question: For a price on the Also Pouring panel: _\"%s to also pouring $X\"_." % side["name"].lower())
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "price":
        b = match_beer(item, beers)
        if b:
            old = b.get("price"); b["price"] = extra
            change = "%s $%.2f" % (b["name"], extra)
            reply = ":moneybag: *%s* pint is now $%.2f (was $%.2f). Change the 10oz too if it moved: _\"%s 10oz is now $X\"_" % (b["name"], extra, old or 0, b["name"])
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "price10":
        b = match_beer(item, beers)
        if b:
            b["price10"] = extra
            change = "%s 10oz $%.2f" % (b["name"], extra)
            reply = ":moneybag: *%s* 10oz is now $%.2f." % (b["name"], extra)
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "abv":
        b = match_beer(item, beers)
        if b:
            b["abv"] = extra
            change = "%s %s%%" % (b["name"], extra)
            reply = ":test_tube: *%s* is now %s%% on the board and menu." % (b["name"], extra)
        else:
            reply = ":grey_question: Couldn't find *%s* on the tap list." % item

    elif action == "newbeer":
        beer, assumed = newbeer.build_beer(item, extra or "")
        known = match_beer(beer["name"], recent)
        if known:   # "just tapped witbier" for a beer we already know: restore it, don't invent it
            recent.remove(known); known.pop("offSince", None); known["tappedDaysAgo"] = 0
            lvl = read_level(msg.get("text", ""), known)
            fresh_keg(known, lvl)
            px = refresh_ten_oz(known, beers)
            beers.append(known)
            change = known["name"] + " back on" + ("; %s 10oz $%.2f" % (known["name"], known["price10"]) if px else "")
            reply = ":beer: *%s* is back on with its old price and tank.%s%s" % (known["name"], lvl, px)
        elif match_beer(beer["name"], beers):
            reply = ":information_source: *%s* is already on the tap list." % beer["name"]
        else:
            _t = SENT_USING_RE.sub("", msg.get("text", ""))
            _p16 = re.search(r"\$\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:for\s+)?(?:a\s+)?(?:16\s*(?:oz|ounce)|pint)\b|(?:16\s*oz|pint)\s*(?:is|=|:|at)?\s*\$\s*(\d{1,2}(?:\.\d{1,2})?)", _t, re.I)
            _p10 = re.search(r"\$\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:for\s+)?(?:a\s+)?10\s*(?:oz|ounce)\b|10\s*oz\s*(?:is|=|:|at)?\s*\$\s*(\d{1,2}(?:\.\d{1,2})?)", _t, re.I)
            if _p16:
                v = float(_p16.group(1) or _p16.group(2))
                if 3 <= v <= 20: beer["price"] = v; assumed = [a for a in assumed if "price" not in a.lower()]
            if _p10:
                v = float(_p10.group(1) or _p10.group(2))
                if 2 <= v <= 15: beer["price10"] = v
            else:                    # nobody gave a 10oz price: it follows the ladder, not a percentage of the pint
                _t10 = ten_oz_for(beer, beers)
                if _t10: beer["price10"] = _t10
            if beer.get("note"):     # whatever was price / tank talk is not a taste line
                n = re.sub(r"\$\s*\d+(?:\.\d{1,2})?\s*(?:for\s+)?(?:a\s+)?\d+\s*(?:oz|ounce)\b|(?<![\w/.$])(?:\d+\s*/\s*\d+|\d+(?:\.\d+)?|\.\d+)\s*bbls?\s*(?:(?:in|out\s+of|of)\s+(?:an?\s+|the\s+)?(?:\d+\s*/\s*\d+|\d+(?:\.\d+)?|\.\d+)\s*bbls?)?(?:\s*tanks?\b)?|\b(?:16|10)\s*oz\s*\$\s*\d+(?:\.\d{1,2})?", "", beer["note"], flags=re.I)
                n = re.sub(r"\s*[,;]\s*(?=[,;]|$)", "", n).strip(" ,;-\u2014")
                # Dec 18 2026: "..., wall line: dark lager" on the end of a new-beer message went up as the tagline
                # "wall line: dark lager". It is the same thing as the wall-line command, so it lands the same way:
                # the tagline on the TV and "Style · tagline" on the menu. A plain "notes:" label just comes off.
                _wl = re.search(r"(?:^|[,;]\s*)(?:the\s+)?(?:(?:wall|board)(?:\s+line)?|tag\s*line)\s*(?:is|:|=|says|reads)\s*(?P<text>\S.{0,60}?)[.!]?\s*$", n, re.I)
                if _wl:
                    n = set_wall_line(beer, _wl.group("text").strip(" ,;-\u2014"))
                else:
                    n = re.sub(r"^(?:(?:tasting|menu)\s+)?notes?\s*[:=]\s*", "", n, flags=re.I).strip(" ,;-\u2014")
                if n: beer["note"] = n
                else: beer.pop("note", None)
            _lvl = read_level(_t, beer) if re.search(r"\d\s*bbl", _t, re.I) else ""
            assumed = [a for a in assumed if not (_lvl and "full" in a.lower())]
            if re.search(r"\bguest\s+tap\b", msg.get("text", ""), re.I): beer["sash"] = "guest tap"; beer["guest"] = True
            beer["tappedAt"] = int(time.time() * 1000)   # the wall shows NEW on it for its first week
            beers.append(beer)
            change = "added " + beer["name"]
            reply = (":beer: *%s* is live on the board and the menu.\n"
                     "_%s \u00b7 %s%% \u00b7 $%.2f%s_%s\n\n"
                     "%sReply here if any of that's wrong and Colby will fix it. "
                     "Make sure it has a POS button before service."
                     % (beer["name"], beer["style"], beer["abv"], beer["price"],
                        (" \u00b7 10oz $%.2f" % beer["price10"]) if beer.get("price10") else "",
                        ("\n" + beer["note"]) if beer.get("note") else "",
                        ("I assumed: %s.\n" % "; ".join(assumed)) if assumed else ""))

    elif action == "add" and (match_beer(item, recent) or match_beer(item, beers)
                              or off_rows(item, data.get("also") if isinstance(data.get("also"), list) else [])):
        # "re add tropical snow dance" / "add Oktoberfest back to the menu": it's a restore, not a new beer.
        # Dec 22 2026: the same for an Also Pouring row that is off the board ("add seasonal cider").
        ex = extra if isinstance(extra, dict) else {}
        return handle_one(msg, data, queue, channel, "back", item, ex.get("line") or msg.get("text", ""))

    elif action in ("add", "needs_button"):
        ex = extra if isinstance(extra, dict) else {}
        section = ex.get("section") if isinstance(extra, dict) else extra
        if action == "add" and not ex.get("woke", True):
            return None   # plain chatter with the word "add" in it, no beer we know - stay quiet
        queue.append({"ts": ts, "action": action, "item": item, "section": section,
                      "text": msg.get("text", ""), "logged": datetime.now().strftime("%Y-%m-%d %H:%M")})
        if action == "needs_button":
            reply = ":pencil: Logged: *%s* needs a POS button." % item
        else:
            reply = (":grey_question: *%s* isn't a beer I know. For a brand-new one: _\"New beer: Name \u2014 Style, 5.2%%, notes\"_ "
                     "and it goes up with a default price.\n%s" % (item, whats_where(data)))

    print("  [%s] %s -> %s" % (action, item if isinstance(item, str) else item.get("name"), change or "queued"))
    return change, (channel, ts, reply) if reply else None


def _git(*args, **kw):
    import subprocess
    return subprocess.run(("git",) + args, capture_output=True, text=True, timeout=kw.get("timeout", 90))

MACHINE_FILES = ("computa_state.json", "computa_queue.json", "computa_health.json", "menu.html", "menu_state.json")

def catch_up():
    """Start every cycle on the newest main, with nothing half-merged in the folder.

    A run on GitHub starts from the commit that was current when it was QUEUED, and a queued run can wait five and
    a half hours for the one before it (Nov 2026: 32 of 52 runs started more than 15 minutes stale, median three
    hours). Its first cycle then read an old state file, replayed hours of Slack, and the pull that followed left
    merge markers in computa_state.json - which the next cycle threw away, so Computa forgot its place, its open
    threads and the sales ledger several times a day.

    Only on GitHub. Local runs and --dry never touch git."""
    if not os.environ.get("GITHUB_ACTIONS") or DRY:
        return
    try:
        if os.path.isdir(".git/rebase-merge") or os.path.isdir(".git/rebase-apply"):
            print("catch-up: a rebase was left half done - backing out of it")
            _git("rebase", "--abort")
        if _git("fetch", "-q", "origin", "main").returncode != 0:
            print("catch-up: fetch failed - carrying on with what's here"); return
        behind = _git("rev-list", "--count", "HEAD..origin/main").stdout.strip() or "0"
        unmerged = _git("diff", "--name-only", "--diff-filter=U").stdout.split()
        if behind == "0" and not unmerged:
            return
        ahead = _git("rev-list", "--count", "origin/main..HEAD").stdout.strip() or "0"
        dirty = [l[3:].strip() for l in _git("status", "--porcelain", "--untracked-files=no").stdout.splitlines() if l.strip()]
        before = _git("rev-parse", "HEAD").stdout.strip()
        if ahead == "0" and not dirty:
            ok = _git("merge", "-q", "--ff-only", "origin/main").returncode == 0
        else:
            # This run has state of its own that never reached GitHub. Its machine files are newer than the ones
            # on main for everything it has done, so keep ours and take everything else from main - no merge.
            keep = {}
            for f in MACHINE_FILES:
                try:
                    txt = open(f, encoding="utf-8").read()
                    if "<<<<<<<" not in txt and ">>>>>>>" not in txt:
                        keep[f] = txt
                except Exception:
                    pass
            ok = _git("reset", "-q", "--hard", "origin/main").returncode == 0
            if ok:
                for f, txt in keep.items():
                    if f in dirty or ahead != "0":
                        open(f, "w", encoding="utf-8").write(txt)
        after = _git("rev-parse", "HEAD").stdout.strip()
        print("catch-up: was %s commit(s) behind main%s - now on %s" % (behind, "" if ok else " and could not move", after[:7]))
        if ok and after != before and not os.environ.get("COMPUTA_CAUGHT_UP"):
            # the code itself may be hours old too: start this cycle again from the fresh copy
            os.environ["COMPUTA_CAUGHT_UP"] = "1"
            sys.stdout.flush()
            os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception as e:
        print("catch-up: %s" % e)


def _last_good(path):
    """The newest copy of a repo file that still parses: main on GitHub first, then this checkout's own commit."""
    if os.path.isabs(path) or path.startswith(".."):
        return None
    for ref in ("origin/main", "HEAD"):
        try:
            r = _git("show", "%s:%s" % (ref, path), timeout=30)
            if r.returncode == 0:
                return json.loads(r.stdout)
        except Exception:
            pass
    return None

def load_json(path, default):
    try:
        return json.load(open(path))
    except FileNotFoundError:
        return default
    except Exception as e:
        # Nov 2026: this used to say "resetting" and hand back nothing, so one bad write (merge markers after a
        # pull) made Computa start over from "now" - missing whatever was typed in between and wiping the ledger.
        good = _last_good(path)
        if good is not None:
            print("  ! %s unreadable (%s) - using the last good copy from git" % (path, e))
            if not DRY:
                try:
                    json.dump(good, open(path, "w"), indent=1, ensure_ascii=False)
                except Exception:
                    pass
            return good
        print("  ! %s unreadable (%s) - resetting" % (path, e))
        return default

def load_timers():
    try:
        t = json.load(open(TIMERS_PATH))
    except Exception:
        t = {}
    return t if isinstance(t, dict) else {}

def bot_user():
    """Computa's own Slack user id, asked for once a run and kept with the timers."""
    tm = load_timers()
    if tm.get("bot_user"):
        return tm["bot_user"]
    try:
        r = slack("auth.test")
    except Exception:
        return None
    if r.get("ok") and r.get("user_id"):
        tm["bot_user"] = r["user_id"]; save_timers(tm)
        return r["user_id"]
    return None

def already_answered(m, me):
    """True when Computa has already reacted to this message or replied under it: a replay, not a new command.
    (Nov 2026: 5 of 90 tap edits were one command applied twice, each time from a stale state file.)"""
    if not me:
        return False
    if me in (m.get("reply_users") or []):
        return True
    return any(me in (r.get("users") or []) for r in (m.get("reactions") or []))

def save_timers(t):
    try:
        json.dump(t, open(TIMERS_PATH, "w"))
    except Exception as e:
        print("  ! timers not saved (%s)" % e)


def run_once():
    state = load_json(STATE_PATH, None)
    queue = load_json(QUEUE_PATH, [])
    now_ts = "%.6f" % time.time()

    # First run: mark every channel as read from NOW. Never replay history -
    # the channels have weeks of old 86s and Computa would act on all of them.
    if state is None or "last_ts" not in state:
        state = {"last_ts": {cid: now_ts for cid in CHANNELS},
                 "started": datetime.now().isoformat(timespec="seconds")}
        if not DRY:
            json.dump(state, open(STATE_PATH, "w"), indent=1)
        print("first run - watching %s from now on, old messages ignored"
              % ", ".join("#" + n for n in CHANNELS.values()))
        return
    # older state files stored one channel's stamp as a bare string
    if isinstance(state["last_ts"], str):
        state["last_ts"] = {cid: state["last_ts"] for cid in CHANNELS}
    for cid in CHANNELS:                       # a channel added later starts from now
        state["last_ts"].setdefault(cid, now_ts)

    # gather new messages from every channel, tagged with where they came from
    msgs = []
    # ...and anything typed under a thread we answered in the last 30 minutes
    threads = state.setdefault("threads", {})
    for tts in list(threads):
        th = threads[tts]
        if time.time() - th.get("opened", 0) > 1800:
            threads.pop(tts, None); continue
        r = slack("conversations.replies", channel=th["channel"], ts=tts, oldest=th["last"], limit=20)
        for m in r.get("messages", []) if r.get("ok") else []:
            if m["ts"] != th["last"] and m["ts"] != tts and not m.get("bot_id") and not m.get("subtype"):
                msgs.append((th["channel"], m)); th["last"] = max(th["last"], m["ts"], key=float)
    me, replayed = bot_user(), []
    for cid, cname in CHANNELS.items():
        r = slack("conversations.history", channel=cid, oldest=state["last_ts"][cid], limit=50)
        if not r.get("ok"):
            print("  ! can't read #%s (%s) - is Computa invited there?" % (cname, r.get("error")))
            continue
        for m in r.get("messages", []):
            if (m["ts"] != state["last_ts"][cid] and not m.get("bot_id")
                    and m.get("type") == "message" and not m.get("subtype")):
                if already_answered(m, me):          # read twice (an old state file) - it was dealt with the first time
                    replayed.append((cid, m)); continue
                msgs.append((cid, m))
    msgs.sort(key=lambda cm: float(cm[1]["ts"]))
    if replayed:
        print("%d message(s) already answered - not acting on them again" % len(replayed))
        for cid, m in replayed:
            state["last_ts"][cid] = max(state["last_ts"][cid], m["ts"], key=float)
        if not msgs and not DRY:
            json.dump(state, open(STATE_PATH, "w"), indent=1)
    if not msgs:
        print("no new messages"); return

    print("%d new message(s)" % len(msgs))
    data, sha = fetch_beers()
    if not validate(data):
        print("  ! beers.json on GitHub failed validation - not touching it this cycle")
        health("bad_json")
        return
    changes, replies = [], []
    for cid, m in msgs:
        r = handle(m, data, queue, cid)
        if not r:
            continue
        change, rep = r
        if change:
            changes.append(change)
        if rep:
            replies.append(rep)

    if changes:
        if not validate(data):
            print("  ! result failed validation - refusing to commit")
            health("bad_result")
            return
        if not commit_beers(data, sha, "; ".join(changes)):
            # Someone else wrote beers.json between our fetch and our commit
            # (the admin page, most likely). Don't advance state, don't reply -
            # next cycle re-reads and re-applies from scratch. Nothing is lost.
            print("  commit rejected - will retry next cycle")
            health("commit_failed")
            return
        print("committed: " + "; ".join(changes))
        website_sync(data, queue)

    for cid, ts_, text in replies:
        if not DRY:
            acknowledge(cid, ts_, text)
        # remember the thread so a correction typed under our reply is seen
        state.setdefault("threads", {})[ts_] = {"channel": cid, "last": ts_, "opened": time.time()}
        if changes:   # and come back to this thread once the wall has actually picked the change up
            state.setdefault("confirm", []).append({"channel": cid, "ts": ts_, "stamp": data.get("updated"), "at": time.time()})

    for cid, m in msgs:
        state["last_ts"][cid] = max(state["last_ts"][cid], m["ts"], key=float)
    if not DRY:
        json.dump(state, open(STATE_PATH, "w"), indent=1)
        json.dump(queue, open(QUEUE_PATH, "w"), indent=1, ensure_ascii=False)
    health("ok")
    if queue:
        print("%d item(s) waiting on a human - see %s" % (len(queue), QUEUE_PATH))


# ---- the receipt: a reaction, not a paragraph (Colby, Oct 20 2026 - the bot's replies were crowding the crew's channel) ----
# A routine command that simply worked gets a :white_check_mark: on the message and no reply. Text still goes in the
# thread when there is something to say: a question, a "read that as", a warning, a status. If the bot lacks the
# reactions:write scope the reply is posted as before, so nothing is lost either way.
QUIET_OK = (":white_check_mark:", ":beer:", ":hourglass:", ":pencil2:", ":moneybag:", ":test_tube:", ":label:", ":arrows_counterclockwise:", ":star:")
_no_reactions = {"flag": False}

def react(cid, ts_, name):
    """Add one reaction; True if it landed. Remembers a missing scope so we stop trying."""
    if _no_reactions["flag"]:
        return False
    r = slack("reactions.add", channel=cid, timestamp=ts_, name=name)
    if r.get("ok") or r.get("error") == "already_reacted":
        return True
    if r.get("error") in ("missing_scope", "not_allowed_token_type", "invalid_auth"):
        _no_reactions["flag"] = True
    return False

def acknowledge(cid, ts_, text):
    """Routine success -> reaction. Anything with a question, warning, read-as or more than one line -> the thread."""
    first = (text or "").strip().split("\n")[0]
    routine = (first.startswith(QUIET_OK) and "\n" not in (text or "").strip() and ":grey_question:" not in text
               and ":warning:" not in text and ":sparkles:" not in text and "which one" not in text)
    # a routine 86 reply has a second line ("Say ... is back on ..."); that line is the only reason it's two lines
    if not routine and first.startswith(QUIET_OK) and ":sparkles:" not in text and ":warning:" not in text and ":grey_question:" not in text:
        rest = [l for l in (text or "").strip().split("\n")[1:] if l.strip()]
        routine = all(l.strip().startswith(("Say _", ":convenience_store:")) for l in rest)
    if routine and react(cid, ts_, "white_check_mark"):
        return
    slack("chat.postMessage", channel=cid, thread_ts=ts_, text=text)


# ---- confirm from the wall: "off the board in two minutes" is checked, not promised ----
WALL_JSON = "https://plattpark.github.io/liveboard/beers.json"
CONFIRM_AFTER = 360     # seconds before we stop waiting and say so

def wall_stamp():
    import urllib.request
    try:
        req = urllib.request.Request(WALL_JSON + "?t=%d" % int(time.time()), headers={"User-Agent": "computa", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return (json.load(r) or {}).get("updated")
    except Exception as e:
        print("  wall: %s" % e)
        return None

def confirm_from_wall():
    state = load_json(STATE_PATH, {}) or {}
    pending = state.get("confirm") or []
    if not pending or DRY:
        return
    live = wall_stamp()
    keep = []
    for c in pending:
        if live and c.get("stamp") and live >= c["stamp"]:
            if not react(c["channel"], c["ts"], "tv"):
                slack("chat.postMessage", channel=c["channel"], thread_ts=c["ts"], text=":tv: On the wall.")
        elif time.time() - c.get("at", 0) > CONFIRM_AFTER:
            slack("chat.postMessage", channel=c["channel"], thread_ts=c["ts"],
                  text=":warning: Six minutes and the wall hasn't picked this up yet. The data is right; the page may be slow to publish - give it a few more, then tell Colby if it still shows the old list.")
        else:
            keep.append(c)
    state["confirm"] = keep
    json.dump(state, open(STATE_PATH, "w"), indent=1)


# ---- cellar sync: Greg's weekly inventory sheet -> tank levels on the wall ----
# Greg keeps one Google Sheet per month ("October 26") with a tab per week ("wk 1".."wk 5");
# column D is the barrels left in the serving tank. A tiny Apps Script web app on Colby's
# account (cellar_levels.gs) serves the newest tab as JSON; the URL lives in computa_config.json
# ({"cellar_url": "..."}). Computa reads it every 30 minutes and only applies a reading once;
# a level someone typed in Slack after the sheet was saved always wins.
CELLAR_EVERY = 1800
BIG_SVS = ("4", "6")       # serving tanks 4 and 6 are the 20-barrel ones (Madagascar Dream and Platty Lite live there)
CELLAR_NAMES = {   # Greg's shorthand -> the name on the wall (anything else goes through match_beer)
    "tropic": "Tropical Snow Dance", "astronaut": "Astronaut Amber", "wit": "Witbier",
    "chela": "Chela Morena", "platty lite": "Platty Lite", "platty": "Platty Lite",
    "kakou": "K\u0100KOU", "cream": "Madagascar Dream", "pumpkin": "Grandma's Pumpkin Pie",
    "nadare": "Nadare", "pistachio": "Nutorious", "ofest": "Oktoberfest", "plattmo": "Plattmosphere",
    "heffe": "Hefeweizen", "berliner": "Berliner", "phaded": "Phaded", "steam": "Steam",
    "x pale": "X Pale", "west c lager": "West Coast Lager",
}
_cellar = {"checked": 0}

def cellar_config():
    d = gh("contents/computa_config.json")
    if not d:
        return {}
    try:
        return json.loads(base64.b64decode(d["content"]).decode())
    except Exception:
        return {}

def cellar_fetch(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "computa"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

def cellar_apply(reading, data, state, force=False):
    """Apply one sheet reading. Returns (changes list, summary lines list)."""
    stamp = str(reading.get("updated") or "")
    key = "%s|%s|%s" % (reading.get("sheet"), reading.get("tab"), stamp)
    seen = state.setdefault("cellar", {})
    if not force and seen.get("applied") == key:
        return [], []
    beers = data.setdefault("beers", [])
    changes, lines, skipped, unknown, offtank = [], [], [], [], []
    big_svs = set(str(x).lower() for x in (reading.get("big_svs") or BIG_SVS))    # the serving tanks that are 20s
    for row in reading.get("levels", []):
        name = str(row.get("name") or "").strip()
        try:
            bbls = float(row.get("bbls") or 0)
        except Exception:
            bbls = 0
        if not name or bbls <= 0:
            continue
        full = CELLAR_NAMES.get(name.lower())
        b = match_beer(full or name, beers)
        if not b:
            unknown.append("%s %.1f" % (name, bbls))
            continue
        # Oct 20 2026: Chela went to kegs and cans, and the sheet's 15.4 bbl (everything left, wherever it sits)
        # landed in a 10 BBL tank drawing. Only a beer that is actually in a serving tank - column C on Greg's
        # sheet - gets its level from the sheet. Kegs, cans and fermenters are reported, never drawn.
        sv = str(row.get("sv") or "").strip().lower()
        on_keg = b.get("vessel") in ("keg", "keg-half")
        # A beer the wall has on a keg stays a keg unless the sheet puts it in a numbered serving tank with more
        # than a keg's worth in it. ("jbt" in column C is the brite tank - Chela sat there while it poured from kegs.)
        if not sv or (on_keg and (not sv[:1].isdigit() or bbls <= 0.6)):
            offtank.append("%s %.1f" % (b["name"], bbls))
            continue
        if not force and stamp and b.get("levelAt") and b["levelAt"] > stamp:
            skipped.append(b["name"])          # someone set it in Slack after Greg saved the sheet
            continue
        # Nov 18 2026: a keg beer that the sheet now shows in a serving tank has moved to the tank (Plattmosphere
        # poured from a half-barrel keg while the next batch fermented). It used to be skipped for good, so the wall
        # would have kept drawing a keg with 18 barrels behind it. Same for a 10 that can't hold what's in it.
        moved = ""
        if on_keg or (b.get("vessel") == "tank10" and bbls > 10):
            label = "20 BBL" if (bbls > 10 or sv in big_svs) else "10 BBL"
            b["vessel"], _ = VESSELS[label]; b["vesselLabel"] = label
            if b.get("sash") == "last keg":
                b.pop("sash", None)
            moved = " (now drawn as a %s tank)" % label
        if b.get("remainingOz") == int(bbls * BBL_OZ) and not moved:
            lines.append("%s %.1f" % (b["name"], bbls)); continue
        b["remainingOz"] = int(bbls * BBL_OZ)
        b["levelAt"] = stamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
        changes.append("%s level %.1f (sheet)" % (b["name"], bbls))
        lines.append("%s %.1f%s" % (b["name"], bbls, moved))
    seen["applied"] = key
    seen["at"] = datetime.now().isoformat(timespec="seconds")
    summary = [":bar_chart: Levels from Greg's sheet (%s, %s): %s" % (reading.get("sheet"), reading.get("tab"), " \u00b7 ".join(lines) or "nothing on the wall")]
    if skipped: summary.append("Kept the newer Slack number for " + ", ".join(skipped) + ".")
    if offtank: summary.append("Not in a serving tank (kegs / cans / fermenter), left as the wall has it: " + ", ".join(offtank) + ".")
    if unknown: summary.append("Not on the wall: " + ", ".join(unknown) + ".")
    for n in (reading.get("notes") or [])[:3]:          # the sheet script saying which week it passed over, and why
        summary.append(":information_source: " + str(n)[:200])
    return changes, summary

def cellar_sync(force=False, reply=None):
    """Every 30 minutes (or on 'sync cellar'): read the sheet, update levels, say what changed."""
    if DRY and not force:
        return
    # The half-hour clock lives in the timers file: on GitHub every cycle is a new process, so a clock kept in
    # memory would fetch the sheet every 90 seconds.
    tm = load_timers()
    if not force and time.time() - max(_cellar["checked"], tm.get("cellar_at", 0)) < CELLAR_EVERY:
        return
    _cellar["checked"] = tm["cellar_at"] = time.time()
    save_timers(tm)
    url = cellar_config().get("cellar_url")
    if not url:
        if reply: slack("chat.postMessage", channel=reply[0], thread_ts=reply[1], text=":grey_question: No cellar sheet is connected yet (computa_config.json has no cellar_url).")
        return
    try:
        reading = cellar_fetch(url)
    except Exception as e:
        print("cellar: fetch failed: %s" % e)
        if reply: slack("chat.postMessage", channel=reply[0], thread_ts=reply[1], text=":warning: Couldn't read the sheet (%s)." % str(e)[:80])
        return
    if not isinstance(reading, dict) or reading.get("error") or not isinstance(reading.get("levels"), list):
        print("cellar: nothing to read (%s)" % str((reading or {}).get("error") if isinstance(reading, dict) else reading)[:120])
        if reply: slack("chat.postMessage", channel=reply[0], thread_ts=reply[1], text=":grey_question: The sheet had nothing to read (%s)." % str((reading or {}).get("error") if isinstance(reading, dict) else "unexpected reply")[:120])
        return
    state = load_json(STATE_PATH, {}) or {}
    before = json.dumps(state, sort_keys=True)
    data, sha = fetch_beers()
    if not validate(data):
        return
    changes, summary = cellar_apply(reading, data, state, force=force)
    if changes:
        if validate(data) and commit_beers(data, sha, "; ".join(changes)):
            print("cellar: " + "; ".join(changes))
        else:
            print("cellar: commit failed, will retry"); state.get("cellar", {}).pop("applied", None)
    if (changes or force) and summary:
        if reply:
            slack("chat.postMessage", channel=reply[0], thread_ts=reply[1], text="\n".join(summary))
        else:
            slack("chat.postMessage", channel=BOARD_CHANNEL, text="\n".join(summary))   # #board
    if not DRY and json.dumps(state, sort_keys=True) != before:     # only when a new reading was taken in
        json.dump(state, open(STATE_PATH, "w"), indent=1)


# ---- SHADOW MODE (Oct 20 2026, built while Colby is away; nothing here changes the wall, except the kegs in 3) ----
# 1. Register mirror: when a bartender marks "<Beer> Pint" sold out at the POS, say in #board what the wall WOULD do.
# 2. Sales-driven levels: pints / 10oz / crowlers rung since the last measured level, turned into barrels, posted
#    once a morning next to the level on the wall - compare with Greg's Monday number before trusting it.
# MIRROR / SALES_LEVELS env: "shadow" (default) posts only; "off" stops; "on" is reserved for after the review.
MIRROR_MODE = os.environ.get("MIRROR", "shadow").strip().lower()
SALES_MODE  = os.environ.get("SALES_LEVELS", "shadow").strip().lower()
# 3. Kegs (Nov 19 2026, no longer shadow): a keg on the wall follows the register. Tanks do not - they stay on Greg's
#    count until the register's numbers have been checked against his Nov 23 sheet. KEG_LEVELS=off stops it.
KEG_MODE    = os.environ.get("KEG_LEVELS", "on").strip().lower()
KEG_STEP_OZ = 48           # leave the wall alone for less than three pints
KEG_EVERY   = 25 * 60      # and write the kegs at most about twice an hour
KEG_FLOOR   = 64           # a last keg is never drawn drier than four pints while it is still on the wall
OZ_BY_SIZE  = (("pint", 16), ("10oz", 10), ("10 oz", 10), ("crowler", 32), ("taster", 4))

def _mt_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Denver"))
    except Exception:
        return datetime.now()

# What a register line is in ounces, and whose tank it came out of. The register's names are not the wall's:
# "🥇 Pistachio Cream Ale" is Nutorious, "Phaded" is a pint with no "Pint" in its name, "Witbier 10oz." ends in a
# full stop, "GUEST Verboten Stealth Haze 16oz." is whatever is on the guest handle. Before Nov 18 2026 only a name
# shaped exactly "<wall name> Pint" counted, which was 6 of the 11 taps. A beer can also carry its own register
# names in beers.json:  "pos": ["Pistachio Cream Ale"].
POS_ALIASES = {"pistachio": "Nutorious", "pumpkin": "Grandma's Pumpkin Pie", "madagascar": "Madagascar Dream",
               "astronaut": "Astronaut Amber", "astro amber": "Astronaut Amber", "chela": "Chela Morena",
               "platty": "Platty Lite", "plattmo": "Plattmosphere", "tropical": "Tropical Snow Dance"}
POS_PINT_NAMES = {"Nutorious": ("Pistachio Cream Ale",)}      # pint buttons with no size in the name
_POS_SKIP = re.compile(r"\b(?:4\s*-?\s*p(?:ac)?ks?|6\s*-?\s*p(?:ac)?ks?|case|kegs?|deposit|shirt|glass|sticker|upcharge|paddle)\b", re.I)
_POS_SIZE = ((re.compile(r"\bpitcher", re.I), 32, "pitcher"), (re.compile(r"\bcrowler", re.I), 32, "crowler"),
             (re.compile(r"\bgrowler", re.I), 64, "growler"), (re.compile(r"\btaster", re.I), 4, "taster"),
             (re.compile(r"\b10\s*oz", re.I), 10, "10oz"), (re.compile(r"\bpint\b|\b16\s*oz", re.I), 16, "pint"))

def pos_line(name, beers):
    """Whose beer a register line is and how many ounces: ('Nutorious', 16, 'pint') for '🥇 Pistachio Cream Ale',
    (None, 32, 'pitcher') for a pitcher with no beer in its name, None for anything that isn't draft out of a
    tank or keg on the wall (cans, kegs to go, merch, food, a beer that isn't pouring)."""
    low = (name or "").lower().strip()
    if not low or _POS_SKIP.search(low):
        return None
    oz = kind = None
    for rx, o, k in _POS_SIZE:
        if rx.search(low):
            oz, kind = o, k; break
    n = norm(low)
    wall = {b.get("name", ""): b for b in beers if b.get("name")}
    best, blen, exact = None, 0, False
    for bn, b in wall.items():
        own = [bn] + [k for k in (b.get("pos") or []) if isinstance(k, str)] + list(POS_PINT_NAMES.get(bn, ()))
        for k in own:
            nk = norm(k)
            if nk and nk in n and len(nk) > blen:
                best, blen = bn, len(nk)
            if nk and nk == n:
                exact = True
    for alias, bn in POS_ALIASES.items():
        if bn in wall and len(alias) > blen and re.search(r"\b" + re.escape(alias) + r"\b", low):
            best, blen = bn, len(alias)
    if best is None and low.startswith("guest"):
        guests = [bn for bn, b in wall.items() if b.get("guest")]
        if len(guests) == 1:
            best = guests[0]
    if oz is None:
        # No size in the name: it is a pint only when the whole name is the beer ("Phaded", "Witbier",
        # "Pistachio Cream Ale"). "Pumpkin Bread" is not a pint of Grandma's Pumpkin Pie.
        if not (best and exact):
            return None
        oz, kind = 16, "pint"
    if best is None:
        return (None, oz, kind) if kind == "pitcher" else None
    return best, oz, kind

BACKFILL_DAYS = 9          # how far back the register is re-read to rebuild what a tank has poured since its level
LEDGER_V = 2               # bump when pos_line learns new register names: every count is then rebuilt once

def _iso(s):
    """An ISO time from beers.json, the state file or Square, as an aware datetime (None if it isn't one)."""
    try:
        t = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def _tally(start_iso, end_iso, led, data, not_before=None, only=False):
    """Add the draft beer rung between two times to the ledger. `not_before` = {beer: time its level was measured}:
    a pour rung before the measurement is already in the measurement, so it is not counted again. `only` limits
    the pass to the beers in `not_before` (the catch-up after a new measurement).
    Returns (pitcher oz with no beer named, anything counted)."""
    not_before = not_before or {}
    q = {"location_ids": [square.LOCATION], "limit": 500, "return_entries": False,
         "query": {"filter": {"state_filter": {"states": ["COMPLETED"]},
                              "date_time_filter": {"closed_at": {"start_at": start_iso, "end_at": end_iso}}},
                   "sort": {"sort_field": "CLOSED_AT", "sort_order": "ASC"}}}
    cursor, unattributed, counted = None, 0, False
    wall = data.get("beers", [])
    while True:
        if cursor: q["cursor"] = cursor
        r = square.call("orders/search", "POST", q)
        for o in r.get("orders", []) or []:
            closed = _iso(o.get("closed_at")) if not_before else None
            for li in o.get("line_items", []) or []:
                hit = pos_line((li.get("name") or "").strip(), wall)
                if not hit:
                    continue
                bn, oz, kind = hit
                try:
                    qty = float(li.get("quantity") or 0)
                except Exception:
                    qty = 0
                if bn is None:
                    if not only:
                        unattributed += oz * qty; counted = True
                    continue
                if bn not in led or (only and bn not in not_before):
                    continue
                if closed and not_before.get(bn) and closed < not_before[bn]:
                    continue
                led[bn]["oz"] += oz * qty; counted = True
                if kind == "pint": led[bn]["pints"] += qty
        cursor = r.get("cursor")
        if not cursor:
            break
    return unattributed, counted

def _pint_items(names):
    """{wall name: Square item id} for '<name> Pint', exact name only - never a guess."""
    out = {}
    for n in names:
        try:
            for score, it in square.search(n + " Pint"):
                if norm(it["item_data"]["name"]) == norm(n + " Pint"):
                    out[n] = it["id"]; break
        except Exception as e:
            print("  shadow map %s: %s" % (n, e))
    return out

def shadow_mirror(state, data):
    if MIRROR_MODE == "off" or not (square and square.enabled()):
        return
    sh = state.setdefault("shadow", {})
    for k in ("mirror_at", "map_at"):                       # the clocks moved to TIMERS_PATH; drop the old copies
        sh.pop(k, None)
    tm = load_timers()
    if time.time() - tm.get("mirror_at", 0) < 240:          # every ~4 minutes is plenty
        return
    tm["mirror_at"] = time.time()
    wall = [b["name"] for b in data.get("beers", [])]
    recent = [b["name"] for b in data.get("recent", [])][:12]
    m = sh.setdefault("map", {})
    missing = [n for n in wall + recent if n not in m]
    if missing and time.time() - tm.get("map_at", 0) > 3600:
        tm["map_at"] = time.time(); m.update(_pint_items(missing))
    save_timers(tm)
    ids = [m[n] for n in wall + recent if m.get(n)]
    if not ids:
        return
    try:
        objs = square.call("catalog/batch-retrieve", "POST", {"object_ids": ids}).get("objects", [])
    except Exception as e:
        print("  shadow mirror: %s" % e); return
    byid = {o["id"]: o for o in objs}
    last = sh.setdefault("last", {})
    t = _mt_now().strftime("%-I:%M%p").lower()
    for n in wall + recent:
        o = byid.get(m.get(n))
        if not o:
            continue
        so = square.sold_out_state(o)
        prev = last.get(n)
        last[n] = so
        if prev is None or so == prev:
            continue
        if so is True and n in wall:
            msg = ":ghost: Shadow · %s - the register marked *%s Pint* sold out. With the mirror on, I'd take *%s* off the wall now. (It's still up.)" % (t, n, n)
        elif so is False and n in recent:
            msg = ":ghost: Shadow · %s - *%s Pint* is back in stock at the register. With the mirror on, I'd put *%s* back on the wall. (It's still off.)" % (t, n, n)
        elif so is True and n in recent:
            msg = ":ghost: Shadow · %s - the register marked *%s Pint* sold out; the wall already has it off. Match." % (t, n)
        else:
            msg = ":ghost: Shadow · %s - *%s Pint* is back in stock at the register; the wall already shows it. Match." % (t, n)
        if not DRY:
            slack("chat.postMessage", channel=BOARD_CHANNEL, text=msg)
        print("  " + msg)

def keg_plan(beers, led):
    """What the kegs on the wall should read by the register: [(name, oz now, oz after, a fresh keg was assumed)].
    A keg has no weekly count; what has been rung since its level was set is the only measure there is.
    More rung than the keg held means a fresh keg went on without anyone saying so, and the count carries into it.
    A 'last keg' has no next keg: it stops at a few pints and waits for the bar to 86 it."""
    caps = {v: cap for v, cap in VESSELS.values()}
    out = []
    for b in beers:
        vessel = str(b.get("vessel") or "")
        l = led.get(b.get("name")) or {}
        cur, oz = b.get("remainingOz"), l.get("oz") or 0
        if not vessel.startswith("keg") or isinstance(cur, bool) or not isinstance(cur, (int, float)) or oz <= 0:
            continue
        if l.get("base") != (b.get("levelAt") or ""):
            continue                                         # that count was not made from this level
        new, fresh = cur - oz, False
        if b.get("sash") == "last keg" or vessel not in caps:
            new = max(new, min(cur, KEG_FLOOR))
        elif new <= 0:
            while new <= 0:
                new += caps[vessel]
            fresh = True
        out.append((b["name"], cur, int(round(new)), fresh))
    return out

def shadow_sales(state, data, sha=None):
    if SALES_MODE == "off" or not (square and square.enabled()):
        return
    sh = state.setdefault("shadow", {})
    sh.pop("sales_at", None)                                 # the clock moved to TIMERS_PATH
    tm = load_timers()
    if time.time() - tm.get("sales_at", 0) < 900:            # every 15 minutes
        return
    tm["sales_at"] = time.time(); save_timers(tm)
    # A count kept by an older pos_line is not worth carrying. Before Nov 18 2026 "🥈 Plattmosphere Pint" matched
    # nothing, and because a count is only restarted when its beer is re-measured, Plattmosphere sat at 1 pint
    # while the register had rung 29. Dropping the ledger and its cursor sends this pass down the lost-ledger path:
    # every beer is counted again from the register, back to its own measurement.
    if sh.get("ledger_v") != LEDGER_V:
        sh.pop("ledger", None); sh.pop("orders_since", None); sh["ledger_v"] = LEDGER_V
    beers = {b["name"]: b for b in data.get("beers", [])}
    # Work on a copy. The ledger and its cursor (orders_since) are saved together or not at all: skipping a save is
    # always safe, because the next pass re-reads the same orders from the saved cursor. That lets a pass that found
    # nothing leave the state file untouched instead of committing a cursor that only moved forward in time.
    led = json.loads(json.dumps(sh.get("ledger") or {}))      # name -> {"base": levelAt, "oz": sold since}
    now = datetime.now(timezone.utc).replace(microsecond=0)
    now_iso = now.isoformat()
    first = not sh.get("orders_since")
    since = sh.get("orders_since") or now_iso
    since_dt = _iso(since) or now
    rebased, behind, measured = False, {}, {}
    for n, b in beers.items():
        base = b.get("levelAt") or ""
        if _iso(base):
            measured[n] = _iso(base)
        if led.get(n, {}).get("base") != base:
            led[n] = {"base": base, "oz": 0, "pints": 0}; rebased = True
            # The measurement is older than where our counting starts (Greg's Monday sheet read on Wednesday, or
            # a ledger that was lost): count what the register sold in between as well, instead of starting at 0.
            t = _iso(base)
            if t and t < since_dt and (now - t).days < BACKFILL_DAYS:
                behind[n] = t
    try:
        if behind:
            _tally(min(behind.values()).isoformat(), since_dt.isoformat(), led, data, not_before=behind, only=True)
            print("  shadow sales: caught up %s from the register" % ", ".join(sorted(behind)))
        unattributed, counted = _tally(since_dt.isoformat(), now_iso, led, data, not_before=measured)
    except Exception as e:
        print("  shadow sales: %s" % e); return
    unattributed += sh.get("pitcher_oz", 0)
    # Kegs follow the register. The wall and the count move together: a keg's level drops by what was rung, its level
    # time becomes this pass's time, and its count restarts from there. If the write to the wall fails, neither moves
    # and the next pass tries again with everything rung since.
    if KEG_MODE == "on" and sha and time.time() - tm.get("kegs_at", 0) >= KEG_EVERY:
        plan = [p for p in keg_plan(data.get("beers", []), led) if p[2] != p[1]]
        if plan and any(led[p[0]]["oz"] >= KEG_STEP_OZ for p in plan):
            fresh = json.loads(json.dumps(data))
            for n, _, new, _ in plan:
                fb = next(x for x in fresh["beers"] if x.get("name") == n)
                fb["remainingOz"], fb["levelAt"] = new, now_iso
            if commit_beers(fresh, sha, "kegs by the register: " + ", ".join("%s %d oz" % (p[0], p[2]) for p in plan)):
                for n, _, new, assumed in plan:
                    beers[n]["remainingOz"], beers[n]["levelAt"] = new, now_iso
                    led[n] = {"base": now_iso, "oz": 0, "pints": 0}
                    if assumed and not DRY:
                        slack("chat.postMessage", channel=BOARD_CHANNEL, text=(
                            ":beer: The register has rung more *%s* than the keg on the wall held, so I've drawn a fresh keg "
                            "and carried the count into it. If that was the last one: `%s is on last keg`." % (n, n.lower())))
                rebased = True
                tm["kegs_at"] = time.time(); save_timers(tm)
                print("  kegs by the register: " + ", ".join("%s %d -> %d oz" % (p[0], p[1], p[2]) for p in plan))
    mt = _mt_now(); day = mt.strftime("%Y-%m-%d")
    report_due = mt.hour == 10 and sh.get("sales_posted") != day
    held = (now - since_dt).total_seconds()
    # Save when a tank was re-measured, when the morning report is due, or when there are sales to record and the
    # last save is half an hour old. Otherwise hold: nothing is lost, the next pass counts from the same cursor.
    if not (first or rebased or report_due or (counted and held >= 1800)):
        return
    sh["ledger"] = led; sh["orders_since"] = now_iso; sh["pitcher_oz"] = unattributed
    # one report a morning, before doors
    if report_due:
        lines = []
        for n, b in beers.items():
            l = led.get(n) or {}
            if not l.get("oz"): continue
            wall = (b.get("remainingOz") or 0) / BBL_OZ
            lines.append("%s %.1f -> %.1f bbl (%d pints)" % (n, wall, max(0.0, wall - l["oz"] / BBL_OZ), l.get("pints", 0)))
        if lines:
            msg = (":ghost: Shadow levels · what sales say since each tank's last measured level: " + " \u00b7 ".join(lines)
                   + ("\nPitchers rung without a beer name: %d (%.2f bbl, not counted above)." % (unattributed / 32, unattributed / BBL_OZ) if unattributed else "")
                   + "\nCompare with Greg's Monday numbers - the wall itself is unchanged.")
            if not DRY:
                slack("chat.postMessage", channel=BOARD_CHANNEL, text=msg)
        sh["sales_posted"] = day; sh["pitcher_oz"] = 0

def shadow_tick():
    if not (square and square.enabled()) or (MIRROR_MODE == "off" and SALES_MODE == "off"):
        return
    try:
        state = load_json(STATE_PATH, {}) or {}
        data, sha = fetch_beers()
        shadow_mirror(state, data)
        shadow_sales(state, data, sha)
        if not DRY:
            fresh = load_json(STATE_PATH, {}) or {}          # run_once may have written since we loaded
            fresh["shadow"] = state.get("shadow", {})
            json.dump(fresh, open(STATE_PATH, "w"), indent=1)
    except Exception as e:
        print("shadow: %s" % e)


# ---- five-second rule: one post to #bar-only each morning at 10:30 MT ----
FIVE_SEC_CHANNEL = "C0B3E5GF6UR"  # bar-only
FIVE_SEC_MARK = "Five seconds."
FIVE_SEC_UNTIL = "2026-10-20"  # stops on its own after this date; bump it to extend
FIVE_SEC_MSG = (
    "*Five seconds.*\n"
    "Every guest who sits down or walks up to the window gets acknowledged inside "
    "five seconds \u2014 eye contact and \u201cbe right with you\u201d counts. "
    "You don't have to be ready for them. They just have to know you saw them."
)


def five_second_nudge():
    """Post the acknowledgment standard daily at the first poll after 10:30 MT.

    Runs through FIVE_SEC_UNTIL, then goes quiet without anyone having to turn it off.

    Dedupes against the channel's own history rather than local state, so a
    runner restart or a handoff mid-morning can't double-post it.
    """
    try:
        from datetime import datetime as _dt
        from zoneinfo import ZoneInfo as _zi

        now = _dt.now(_zi("America/Denver"))
        if now.strftime("%Y-%m-%d") > FIVE_SEC_UNTIL:
            return
        if now.hour != 10 or now.minute < 30:
            return

        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        hist = slack(
            "conversations.history",
            channel=FIVE_SEC_CHANNEL,
            oldest="%.6f" % midnight.timestamp(),
            limit=200,
        )
        for m in (hist or {}).get("messages") or []:
            if FIVE_SEC_MARK in (m.get("text") or ""):
                return

        slack("chat.postMessage", channel=FIVE_SEC_CHANNEL, text=FIVE_SEC_MSG)
        print("five-second nudge posted")
    except Exception as e:
        print("five_second_nudge: %s" % e)


def scheduled_posts():
    """The pre-shift brief and the Sunday outlook (briefs.py) - each posts once, on the first cycle after its time."""
    if not briefs or DRY:
        return
    try:
        briefs.tick(slack, lambda: fetch_beers()[0], lambda: load_json(QUEUE_PATH, []))
    except Exception as e:
        print("scheduled_posts: %s" % e)


if __name__ == "__main__":
    if "--status" in sys.argv:
        h = load_json(HEALTH_PATH, {}); st = load_json(STATE_PATH, {}); q = load_json(QUEUE_PATH, [])
        print("last ok:      %s" % h.get("last_ok", "never"))
        print("failures:     %s%s" % (h.get("fails", 0), (" (" + h.get("last_error","") + ")") if h.get("fails") else ""))
        print("watching since: %s" % st.get("started", "?"))
        print("waiting on a human: %d" % len(q))
        for item in q: print("   - %s: %s" % (item.get("action"), item.get("item")))
        sys.exit(0)
    if "--watch" in sys.argv:
        print("watching %s every %ds - ctrl-c to stop" % (", ".join("#"+n for n in CHANNELS.values()), POLL_SEC))
        while True:
            try:
                run_once()
                confirm_from_wall()
                shadow_tick()
                five_second_nudge()
                scheduled_posts()
                cellar_sync()
            except Exception as e:
                print("error: %s" % e)
                try: health("exception")
                except Exception: pass
            time.sleep(POLL_SEC)
    else:
        catch_up()
        run_once()
        confirm_from_wall()
        shadow_tick()
        five_second_nudge()
        scheduled_posts()
        # Nov 18 2026: this line was only in --watch. GitHub runs one pass per cycle, so Greg's sheet had not been
        # read since someone typed "sync cellar" on Oct 20, and the tanks sat on that week's numbers for a month.
        try:
            cellar_sync()
        except Exception as e:
            print("cellar: %s" % e)
